# File descriptors

PyShell and each PyTerminal have a `Descriptors` table with slots 0–63. Standard input, output and error begin at 0, 1 and 2. Scripts receive the current table as `fd`. Imported `pyos.fd` refers to the primary console table. The ordinary `open` hook remains text-oriented. For byte I/O use the following guest Python.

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

Bad descriptors or access modes raise OSError 9, exhaustion 24, unsupported control 25 and nonseekable endpoints 29. See [DevFS](devfs.md) for ioctl requests. Redirection temporarily binds the session's standard descriptions while the command runs. Graphical interactive stdin requires the terminal event loop. The tables are Python objects within a privileged interpreter. No process isolation, descriptor inheritance or native syscall entry exists.
