# PyShell and PyCoreutils

PyShell reads PS/2 or serial input, dispatches registered Python callables with
`main(argv, context)` semantics and displays `pyos:<cwd>$ `. Context contains the
VFS, output console, environment, logger, scheduler and command registry. The
returned integer becomes `$?`; empty input returns 0, unknown commands 127, parse
failures 2 and recoverable command failures 1. Exceptions retain diagnostics.

Parsing supports whitespace, single/double quotes, empty quoted arguments,
backslash escapes, `$NAME` and `$?` expansion outside single quotes. Backslashes
before ordinary characters inside double quotes are preserved for Python source.
Use `<`, `>`, `>>` and `|` for redirection and buffered pipelines. Unquoted final components accept `*` and `?`. See [Unix utilities](unix-compatibility.md) for PATH lookup, administration commands and stream limits. Background processes have explicit commands. POSIX job groups and command substitution are unavailable.
Environment values are in a Python dictionary; `env` displays them. `hostname`
updates the hostname and the RAM configuration and, when writable, the configured home volume. Shell assignment syntax is not supported.

Input: printable ASCII, Backspace, Ctrl-C to discard a line, history Up/Down,
logical Left/Right edits and a 64-entry history. Lines are limited to 512 characters.
The current editor renders its visual insertion point at line end even when the
logical edit position moves; multiline editing is limited. The framebuffer API
itself supports explicit cursor positioning. Ctrl-D exits an empty REPL line.
Serial terminal escape handling supports arrow sequences, not a complete terminal
emulator; bare Escape does not implement a shell action.

Commands: `help echo clear pwd cd ls cat touch mkdir rmdir rm cp mv uname version
hostname uptime free ps dmesg env python spawn output kill wait kpython panic reboot shutdown`. Argument counts and
unsupported options are checked. `ls` lists actual VFS nodes; `ps` shows both user processes and
cooperative kernel tasks; `free` reports allocator and GC domains; `dmesg` reads the
bounded kernel log. These are independent implementations, not GNU programs.

`python /path.py` executes a file in a new user process. `python -c "source"`
runs inline code. `python -m module` executes a module and `python -V` prints the CPython version. Bare `python` starts a private interactive process that
accepts statements and indented blocks terminated by an empty line. Use
`spawn` to launch a background job, `ps` to inspect it, `output PID` to read
its output and `wait PID` to collect it. `kill PID` terminates a user process.
`kpython` runs trusted files or inline code with full supervisor privilege.
See [process controls](processes.md) and [the Python API](application-api.md).

`shutdown` and `reboot` synchronize mounted filesystems, flush disks and stop storage controllers first. `shutdown` uses Q35's PM1 control and must actually stop QEMU or report failure.
`reboot` writes the Q35 reset-control register. The Windows launcher keeps QEMU running through the reset. Test harnesses using `-no-reboot` exit instead.

## Deliberate kernel panic

Save your work before running `panic`. The command takes no arguments and
does not ask for confirmation. It synchronizes mounted filesystems first.
If synchronization fails, the shell reports the error and cancels the command.

The native panic handler stops scheduling and prints diagnostics over
the frozen display and on COM1. It includes CPU and memory state, registers
and up to ten named stack frames. The 8×16 bitmap console leaves the
desktop visible past the end of each line. A supervisor exception includes
the Python traceback. A manual panic has no Python exception. Ordinary
user errors stay in the affected process.

### Restarting in place

When the prompt appears, PyOS waits indefinitely for an explicit choice.

| Keyboard | Serial command followed by Enter | Result |
|---|---|---|
| F5 | `restart` | Start a fresh kernel in the running VM |
| Esc | `halt` | Halt all CPUs until you close and relaunch QEMU |

F5 uses the **same kernel already loaded in memory**. It skips firmware
and the bootloader. It discards processes, unsaved edits, RAM files and the
old interpreter. The original display mode and hardware timebase remain.
The kernel discovers devices again and remounts a recognized PyOS home
disk. Manually mounted volumes need to be mounted again. A restart is
an attempt and may fail. There is no automatic retry.

The prompt requires working hardware initialization, stopped disk drivers
and confirmation from all other CPUs. The deliberate command syncs first.
An unexpected supervisor exception does not sync and cannot offer recovery
with a writable disk volume mounted. Native CPU faults, initialization
failures, missing imports, interpreter exhaustion and failed safety checks
leave the machine halted. A missing kernel module requires a corrected
image. If the screen says `System halted`, close and relaunch QEMU.

See the [manual panic](screenshots/desktop-panic.png),
[supervisor traceback](screenshots/desktop-panic-traceback.png) and
[page fault](screenshots/desktop-panic-page.png) captures.

## Desktop commands

`startdesktop` starts graphical ownership and `logout` returns to text.
`desktop-info` reports the active display, cursor, input counters, surfaces,
frame timings, garbage collections, window geometry and focus. The commands
`pyterminal pyfiles pyedit pytop pysettings pycalculator about pydisk` open the
corresponding [applications](graphical-applications.md). During desktop operation
the serial command reader polls up to 128 bytes per pass, accepts a 1,024-character
line and dispatches synchronously. Use a terminal window for interactive input.
