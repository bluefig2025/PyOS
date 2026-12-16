# File descriptors

PyShell and each PyTerminal have a `Descriptors` table with slots 0–63. Standard input, output and error begin at 0, 1 and 2. Trusted `kpython` scripts receive the current table as `fd`. Imported `pyos.fd` refers to the primary console table. The ordinary `open` hook remains text-oriented. For byte I/O use the following guest Python.

```python
a = fd.open('/home/user/bytes', 'w+')
try:
    fd.write(a, b'hello')
    fd.lseek(a, 0)
    b = fd.dup(a)
    try:
        print(fd.read(b, 2), fd.read(a, 3))
    finally:
        fd.close(b)
finally:
    fd.close(a)
```

Output is `b'he' b'llo'`. Duplicates reference a shared description containing byte offset, path, mode and device endpoint. Final close releases the VFS reference. Modes are `r`, `w` (truncate), `a` (append) and their `+` variants. Seeking uses origin 0, 1 or 2. A write beyond EOF zero-fills a gap. Reads and rewritten files are limited to 4 MiB. Close descriptors explicitly.

Bad descriptors or access modes raise OSError 9, exhaustion 24, unsupported control 25 and nonseekable endpoints 29. See [DevFS](devfs.md) for ioctl requests. Redirection temporarily binds the session's standard descriptions while the command runs. Graphical interactive stdin requires the terminal event loop. These tables remain in the privileged interpreter. [User programs](processes.md) receive a copy of redirected input through `fd.read(0, size)` and a bounded output channel through `fd.write(1, data)` and `fd.write(2, data)`. They cannot inherit arbitrary open files or access devices. Each PID has
a separate supervisor-side table. Entries 3–63 hold ordinary files. Duplicates
share offsets. The filesystem server resolves paths against the process's
own working directory, checks normalized paths before opening or modifying
files, and releases references on completion, fault or termination. The user
library splits large transfers into 32 KiB requests. See the [API](application-api.md).
