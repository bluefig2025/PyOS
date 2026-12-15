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
- Programs have no direct disk, device or kernel access. `open` raises an
  access error. External imports and floating point are disabled. Use shell
  redirection for text. The input, arguments and source must fit into 128 KiB.
  Captured output is limited to 8 KiB. There is no CPython binary ABI.

```sh
echo hello | python -c "fd.write(1, fd.read(0, 100))" > /tmp/message
cat /tmp/message
```

## Trusted supervisor code

Built-in desktop apps and explicit `kpython` diagnostics use the privileged
interpreter. Only run trusted code through that command. Its scripts can call
`pyos.filesystem`, `pyos.console`, `pyos.system`, VFS `open` and the full
[session descriptor API](file-descriptors.md). They can also access PyHAL
and disrupt the entire system. The kernel does not retry a failed user script
with higher privileges. See [storage](persistent-storage-guide.md) for persistence.
