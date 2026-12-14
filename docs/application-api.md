# Application API

Create a VFS text file with `pyos.filesystem.write`, then use `python /path.py`:

```python
from pyos import system, filesystem, console
print(system.version())
print(system.uptime())  # integer seconds from hardware timer
filesystem.write('/tmp/message', 'Hello from PyOS!\n')
print(filesystem.read('/tmp/message'))
with filesystem.open('/tmp/other', 'w') as file:
    file.write('text')
console.write('Framebuffer and serial output\n')
```

`system`: `version()`, `uptime()`, `memory_report()`. `filesystem`: `open(path,
mode)`, `read`, `write`, `listdir(path='.')`, `stat`. `console`: `write`, `clear`.
All currently bind to singleton kernel services. Application globals provide
`__name__`, `__file__`, VFS `open` and mirrored `print`. Normal imports can load
source from `/home/user` and `/usr/lib`. Imported modules using built-in print
currently emit to serial; call `console.write` for explicit mirrored output.

Code runs in a shared interpreter, one address space and ring 0. It can access
kernel modules and PyHAL, exhaust shared resources or hang the system. The API
is a convenience layer, not sandboxing. There are no user IDs, privilege checks,
isolated processes, full POSIX APIs or networking. See [descriptors](file-descriptors.md) for binary files and [storage](persistent-storage-guide.md) for persistence. No CPython
extension/standard-library compatibility is implied. Floating point is disabled.

Application exceptions print MicroPython tracebacks on serial and a summary on
both consoles, returning shell status 1. `SystemExit` returns to the shell without
shutting down the interpreter. Long programs must cooperate with the scheduler;
there is no preemptive interrupt of Python execution.
