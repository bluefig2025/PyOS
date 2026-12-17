# Python application API

## User programs

Open PyEdit, save this example as `/home/user/worker.py` and start it twice
from PyTerminal with `spawn /home/user/worker.py`. Read each copy's output
with `output PID` and collect its final status with `wait PID`.

```python
import process

print("PyOS", process.version(), "PID", process.getpid())
for step in range(5):
    print(step, process.ticks_ms())
    process.sleep_ms(500)
```

`python file.py`, `python -c "code"`, scripts invoked through PATH and ordinary
interactive Python use the [user-mode runtime](processes.md). The shell reads
the source and supplies it to a fresh interpreter. A REPL keeps its interpreter
until exit. Private allocations are reclaimed even after a user page fault.

- `process.getpid()` returns the numeric PID. `process.ticks_ms()` returns
  the guest timer in milliseconds with 10 ms resolution. `process.sleep_ms(n)`
  suspends the process for a timer-based delay. `process.version()` reads the
  OS version. `from pyos import system` provides the same small module.
- `argv` contains the script path and arguments. `__file__` identifies the source.
  `print` and `fd.write(1, data)` or `fd.write(2, data)` share bounded output.
  `fd.read(0, size)` reads the private copy of redirected input as bytes.
- Exit with `sys.exit(code)`. Only the low eight bits are retained. Uncaught
  Python exceptions print a traceback into process output and return status 1.
- `process.cpu()` returns the current processor index. It can change on resumption.
- Programs have no raw disk, device or kernel access. The [CPython port](runtime-port.md) supports floating point and Python source imports. The input, arguments and source must fit into 128 KiB.
  Captured output is limited to 8 KiB. Native extension loading is unavailable.

```sh
echo hello | python -c "fd.write(1, fd.read(0, 100))" > /tmp/message
cat /tmp/message
```

## Files from user mode

`open` and `io.open` accept a path and a mode such as `r`, `w`, `a`, `r+`, `wb` or `w+b`.
Reads in text mode take a byte count and decode UTF-8. Read complete characters.
Seek and tell use byte offsets. Use binary mode for arbitrary byte boundaries.

```python
import os

os.chdir('/tmp')
with open('notes.txt', 'w+') as f:
    f.write('saved by PID ' + str(os.getpid()))
    f.seek(0)
    print(f.read())
print(os.stat('notes.txt')['size'])
```

The user `os` module offers `getcwd`, `chdir`, `listdir`, `stat`, `mkdir`,
`remove`, `rmdir`, `rename` and descriptor calls. `os.open(path, mode)` takes
a string mode and returns a descriptor number. `os.stat` returns a dictionary.
`fd.open`, `read`, `write`, `lseek`, `dup` and `close` use the same private table.
Each process starts in its caller's directory. It can read regular guest files
outside `/dev` and write under `/tmp` and `/home/user`. These directories
are shared by this single-user system. See [descriptors](file-descriptors.md).

## Trusted supervisor code

The shell, compositor, transport drivers and explicit `kpython` diagnostics use the privileged
interpreter. Only run trusted code through that command. Its scripts can call
`pyos.filesystem`, `pyos.console`, `pyos.system`, VFS `open` and the full
[session descriptor API](file-descriptors.md). They can also access PyHAL
and disrupt the entire system. The kernel does not retry a failed user script
with higher privileges. See [storage](persistent-storage-guide.md) for persistence.
