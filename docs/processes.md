# Processes in PyOS 26.0

## Try two jobs

From PyTerminal or the text console, run these commands. The first job runs a
Python loop with no sleep or yield. The second runs a native user-mode loop.
Both are safe to stop with the process controls.

```sh
spawn -c "while True: pass"
spawn --probe spin
ps
python -c "import process; print(process.getpid(), 6*7)"
ps
```

The first two PIDs should gain slices and preemptions while the third prints
its PID and 42. Open PyTop, select a PID, click **End process** and confirm.
Alternatively use `kill PID`. Substitute the number printed by `spawn` for
`PID`. Run `wait PID` for each finished child to print output and release its
status slot. PyTop also offers **Reap** for a completed job. Background
processes outlive the launching terminal. Closing a terminal cancels its
foreground job and interactive session.

![PyTop observing two busy processes](screenshots/desktop-processes.png)

| Command | Effect |
|---|---|
| `python script.py arg` or `python -c "code"` | Run a foreground program. Ctrl+C stops a foreground loop in PyTerminal. |
| `python` | Open an isolated interpreter. Enter a blank line after an indented block. Ctrl+D leaves the prompt. |
| `spawn script.py arg` or `spawn -c "code"` | Start a background program and print its PID. |
| `ps` | List user processes followed by cooperative kernel tasks. The two ID spaces are separate. |
| `cat /proc/processes` | Show PID, name, state, dispatch count, timer preemptions and exit status. |
| `output PID` | Read the current captured output without changing process state. |
| `kill PID` | Stop a process. A killed process has status 137. |
| `wait PID` | Collect a completed process or wait for it to finish. Use `echo $?` to see the status. |

`python --probe read` deliberately makes a user-mode access to supervisor
memory. Expect page fault vector 14, status 142 and a usable prompt afterward.
Other built-in diagnostics cover a write to code (`write`), execution from
the stack (`execute`), a missing stack guard page (`guard`) and invalid syscall
ranges (`copy`). These execute from the same fixed image as regular programs.

## What runs where

The trusted supervisor still runs PyInit, the shell, device drivers, PyDesktop
and the built-in graphical applications. Their Python callbacks are cooperative.
PyShell launches normal Python files, inline commands and interactive sessions
in independent MicroPython runtimes. Each has its own globals, heap, stack
and hardware address space. A program cannot import `pyhal` or kernel modules.
See [the application API](application-api.md) for the permitted interfaces.

**The system console is privileged.** The explicit `kpython` compatibility
command executes trusted diagnostics in the kernel interpreter. Anyone with
shell access can invoke it or administer any process. This is a single-user
development system. It has no authentication, user accounts, process ownership
policy or protection against malicious administrators. Use trusted VM images.

## Scheduling and traps

On the single x86-64 CPU, the PIT generates IRQ0 at nominally 100 Hz. The
interrupt stub saves the general registers, vector, error and CPU return
frame. After acknowledging the interrupt the dispatcher selects a return
frame. No Python or garbage collection runs inside the switch.

- A supervisor tick selects the next ready process in round-robin order.
  With none ready the supervisor continues. A user tick increments that
  process's preemption count and returns to the interrupted supervisor.
  A continuously busy child can run for one nominal 10 ms tick at a time.
  Supervisor turns keep the desktop, input and device handling responsive.
- The kernel retains its interrupted stack. TSS.RSP0 points at a separate
  supervisor trap stack used on transitions from ring 3. The scheduler changes
  CR3 and uses `iretq` to restore the selected register frame. Sleeping, exiting
  and waiting for a REPL statement give control back early.
- The only user-callable software interrupt gate is `int 0x80`. RAX holds
  the call number and result. RDI and RSI hold arguments. Services are exit,
  bounded output, PID, ticks in milliseconds, sleep and waiting for a statement.
  Unknown calls return -38. Output copies validate length, overflow, user
  bounds and guard overlap before reading from the owning physical allocation.
- Ordinary user faults save vector-derived status, error, RIP and page fault
  address. The kernel returns to its own page tables and releases the complete
  allocation. Missing pages, writes to code and execution of data are tested.
  Supervisor faults, NMI, machine checks and double faults retain kernel
  diagnostics. No arbitrary executable loader or floating-point context
  switching is implemented. Both ports use general registers only.

## Memory and limits

Each live process requires a contiguous allocation of 516 zeroed 4 KiB pages.
Four pages implement the translation hierarchy. The other 512 back a private
2 MiB region at `0x400000000000`. The original kernel and MMIO mappings remain
supervisor-only. The user branch maps the following offsets.

| Offset range, end exclusive | Access | Purpose |
|---|---|---|
| `0–0x80000` | Read, execute | Fixed runtime image |
| `0x80000–0xc0000` | Read | Constants |
| `0xc0000–0x19f000` | Read, write | Runtime data, BSS and private GC heap |
| `0x19f000–0x1a0000` | Unmapped | Stack guard |
| `0x1a0000–0x1e0000` | Read, write | Stack |
| `0x1e0000–0x200000` | Read | Source, arguments and redirected input |

NX support is required. The user program has no writable executable pages.
The supervisor retains its broad identity mapping. Each process has up to
128 KiB of combined source, arguments and input, 8 KiB of captured output and
a maximum requested sleep of one day. Output beyond the cap is discarded and
reported. Interactive input accepts up to 16 KiB per submitted statement.
The 12 slots include completed records until collected. Their physical pages
are returned immediately upon termination. PIDs increase until reboot and
do not wrap. Allocation can fail on fragmented physical memory.

PyTerminal tracks foreground work asynchronously. The graphical serial
diagnostic console and redirected desktop commands limit their synchronous
wait to 150 guest milliseconds. Longer jobs remain available by PID. Collect
output with `wait PID`. Slow redirects can therefore require another command.
The text console waits synchronously while hardware scheduling continues.

## Validation

`make test-processes` builds the guest and runs `tests/desktop/processes.py`
under automatic acceleration and explicit TCG. On KVM-capable Debian the first
run uses KVM. The suite checks hardware faults, same-address private heaps,
non-yielding loops, job controls, an unsaved editor, REPL state, saturation,
stale PIDs, memory reclamation and recovery after a private heap failure.
The native allocator tests are part of `make test`.

See the [26.0 validation results](process-validation.md).
