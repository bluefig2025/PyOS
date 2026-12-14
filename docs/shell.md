# PyShell and PyCoreutils

PyShell reads PS/2 or serial input, dispatches registered Python callables with
`main(argv, context)` semantics and displays `pyos:<cwd>$ `. Context contains the
VFS, output console, environment, logger, scheduler and command registry. The
returned integer becomes `$?`; empty input returns 0, unknown commands 127, parse
failures 2 and recoverable command failures 1. Exceptions retain diagnostics.

Parsing supports whitespace, single/double quotes, empty quoted arguments,
backslash escapes, `$NAME` and `$?` expansion outside single quotes. Backslashes
before ordinary characters inside double quotes are preserved for Python source.
Use `<`, `>`, `>>` and `|` for redirection and buffered pipelines. Unquoted final components accept `*` and `?`. See [Unix utilities](unix-compatibility.md) for PATH lookup, administration commands and stream limits. No job control or command substitution.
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
hostname uptime free ps dmesg env python reboot shutdown`. Argument counts and
unsupported options are checked. `ls` lists actual VFS nodes; `ps` labels actual
cooperative tasks; `free` reports allocator and GC domains; `dmesg` reads the
bounded kernel log. These are independent implementations, not GNU programs.

`python /path.py` executes VFS source with a fresh globals dictionary. `python -c
"source"` executes an inline program. Bare `python` starts a shared-state REPL
namespace with expression display, statements and indented blocks terminated by
an empty line. Application print/open are bound to console/VFS. The Python
interpreter and imported modules remain shared; a fresh globals dictionary does
not confer process isolation or restricted access.

`shutdown` and `reboot` synchronize mounted filesystems, flush disks and stop storage controllers first. `shutdown` uses Q35's PM1 control and must actually stop QEMU or report failure.
`reboot` writes the Q35 reset-control register; with the launcher's `-no-reboot`,
QEMU exits. Neither command reports fabricated success.

## Desktop commands

`startdesktop` starts graphical ownership and `logout` returns to text.
`desktop-info` reports the active display, cursor, input counters, surfaces,
frame timings, garbage collections, window geometry and focus. The commands
`pyterminal pyfiles pyedit pytop pysettings pycalculator about pydisk` open the
corresponding [applications](graphical-applications.md). During desktop operation
the serial command reader polls up to 128 bytes per pass, accepts a 1,024-character
line and dispatches synchronously. Use a terminal window for interactive input.
