# Processes in PyOS 26.0

[Installed system guide](installed-system.md) · PyOS 26.0 now supports a writable ext2 root, PyInit as PID 1, service control, persistent logs and a signed local package repository. The live boot path still uses a RAM root.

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

Every built-in window has a separate PID, interpreter, heap and page
tables. App callbacks run in ring 3. PyEdit holds document contents and edit
history in its process. PyTerminal owns its line editor and sends commands to
a trusted shell session. The compositor owns surfaces and title bars, checks
drawing commands and clips them to the client's content area. Ending a client
discards its unsaved data. The desktop collects that client's status and
releases its resource references automatically.

`drv-input` decodes PS/2 events. `drv-block` handles VirtIO block requests,
ATA identification and command construction. Both are protected resident
processes. If one exits the supervisor starts a replacement on demand.
Hardware initialization, interrupt handling, PCI, MMIO, DMA, queue submission
and completion stay trusted. See [driver boundaries](driver-framework.md).

PyShell launches normal Python files, inline commands and interactive sessions
in independent CPython 3.13.5 runtimes. They use private working directories
and descriptor tables. See the [application API](application-api.md) for
examples. A script cannot import `pyhal` or supervisor modules.

**The system console is privileged.** The explicit `kpython` compatibility
command executes trusted diagnostics in the kernel interpreter. Anyone with
shell access can invoke it or administer any process. This is a single-user
development system. It has no authentication, user accounts, process ownership
policy or protection against malicious administrators. Use trusted VM images.

## Scheduling and traps

The Windows and Debian launchers default to two virtual CPUs. Use
`Launch-PyOS.bat --cpus 4` or `CPUS=4 make run` for four. The kernel starts up
to eight CPUs from enabled ACPI MADT processor entries. It sends INIT and
startup IPIs through the xAPIC. Each secondary CPU enters long mode from a
reserved low memory page and installs its own descriptor tables and stacks.
Unavailable startup resources leave the boot CPU operational.

Read `cat /proc/cpuinfo` to check the online count and per-CPU ticks. The
last `ps` column is a cumulative mask of processors that ran each PID. For
example, `0x3` means CPUs 0 and 1 have both run the process at different
times. A process can migrate but cannot run on two CPUs simultaneously.

The PIT generates IRQ0 at nominally 100 Hz on the boot CPU. The
interrupt stub saves the general registers, vector, error and CPU return
frame. After acknowledging the interrupt the dispatcher selects a return
frame. No Python or garbage collection runs inside the switch.

- The boot CPU sends scheduling interrupts to the other CPUs. They run
  ordinary user processes from a shared round-robin queue. Selection, ownership,
  request handoff and exit are serialized with interrupts masked. A remote
  kill waits for the owner CPU to leave the old page tables before reclaiming
  memory. Idle CPUs halt until the next interrupt.
- On CPU 0 a supervisor tick selects the next ready process in round-robin order.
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
  bounded output, PID, CPU index, ticks in milliseconds, sleep, waiting for
  a statement, request/reply messages, FS base, firmware epoch and private heap growth.
  Unknown calls return -38. Output copies validate length, overflow, user
  bounds and guard overlap before reading from the owning physical allocation.
- Ordinary user faults save vector-derived status, error, RIP and page fault
  address. The kernel returns to its own page tables and releases the complete
  allocation. Missing pages, writes to code and execution of data are tested.
  Supervisor faults, NMI, machine checks and double faults retain kernel
  diagnostics. The scheduler saves and restores FS base and x87/SSE state. Arbitrary executable loading is unavailable.

## Requests and replies

`SYS_CALL` blocks the calling process on its own message buffer. The kernel
checks the full 64 KiB response capacity against writable private pages.
The supervisor copies typed values through `pyhal.request` and `pyhal.reply`.
A waiting process cannot mutate its request or supply another process's PID.
The interpreter never evaluates message contents as code. The PyTerminal
service explicitly accepts shell commands from that window only.

Ordinary file requests are serviced outside interrupts at scheduler safe
points and while waiting for foreground jobs. Window and driver services
are event-driven. The supervisor calls them on CPU 0 using a privileged
dispatch interrupt and a budget of 512 turns for startup and 64 per subsequent transaction. A turn ends
on a message, a timer tick or exit. These synchronous services can still
delay a frame. They share no Python objects with the caller.

## Memory and limits

Each live process starts with 2,593 contiguous zeroed 4 KiB pages. The translation
hierarchy uses 33 pages and 10 MiB backs the private region. The new user branch
begins at `0x400000000000`. Kernel and MMIO mappings remain supervisor-only.

| Offset range, end exclusive | Access | Purpose |
|---|---|---|
| `0–0x400000` | Read, execute | Shared runtime code |
| `0x400000–0x1200000` | Read | Shared constants and frozen modules |
| `0x1200000–0x19ff000` | Read, write | Private runtime data, BSS, TLS and heap |
| `0x19ff000–0x1a00000` | Unmapped | Stack guard |
| `0x1a00000–0x1be0000` | Read, write | Stack |
| `0x1be0000–0x1c00000` | Read | Source, arguments and redirected input |
| `0x1c00000–0x3c00000` | Read, write when committed | Up to 32 MiB of extra heap |

`SYS_GROW` appends a zeroed 1 MiB run. The kernel chooses the address and
tracks every run for cleanup. Freed heap pages can be reused within the process.
The physical allocator gets the runs back on exit, fault or kill.

NX support is required. The user program has no writable executable pages.
The supervisor retains its broad identity mapping. Each process has up to
128 KiB of combined source, arguments and input, 8 KiB of captured output and
a maximum requested sleep of one day. Output beyond the cap is discarded and
reported. Interactive input accepts up to 16 KiB per submitted statement.
There are 64 process slots. Two resident drivers, one process per open window
and ordinary jobs use this pool. Completed jobs retain a slot until collected. Their physical pages
are returned immediately upon termination. PIDs increase until reboot and
do not wrap. Allocation can fail on fragmented physical memory.

PyTerminal tracks foreground work asynchronously. The graphical serial
diagnostic console and redirected desktop commands limit their synchronous
wait to 1,500 guest milliseconds. Longer jobs remain available by PID. Collect
output with `wait PID`. Slow redirects can therefore require another command.
The text console waits synchronously while hardware scheduling continues.

## Validation

`make test-processes` builds the guest and runs `tests/desktop/processes.py`
under automatic acceleration and explicit TCG. On KVM-capable Debian the first
run uses KVM. The suite checks hardware faults, same-address private heaps,
non-yielding loops, job controls, an unsaved editor, REPL state, saturation,
stale PIDs, memory reclamation and recovery after a private heap failure.
The multicore suite additionally checks single-CPU fallback, simultaneous
CPU progress, worker recovery, window termination, descriptor cleanup,
binary I/O and path restrictions. Native allocator tests are part of `make test`.

See the [CPython validation results](cpython-validation.md).
