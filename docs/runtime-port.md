# CPython on PyOS 26.0

The guest runs CPython 3.13.5 directly on the x86-64 PyOS kernel. The firmware
loads one kernel ELF. It contains the supervisor and static user runtime. Full images also load the [dynamic application runtime](application-runtime.md).
Windows needs QEMU and firmware to run the VM. It needs no Python installation.

## Try it in PyTerminal

```sh
python --version
python -c "import sys, math, json; print(sys.implementation.name, sys.platform, math.pi, json.dumps([1,2]))"
python
```

At the `>>>` prompt, enter these lines one at a time. Ctrl+D returns to PyShell.

```python
from pathlib import Path
from decimal import Decimal
p = Path('/tmp/result.txt')
p.write_text(f'{Decimal(1) / 8}')
p.read_text()
```

Save a Python file as `/home/user/demo.py` and run `python -m demo` or
`python /home/user/demo.py`. Save under a mounted writable home to keep files
across boots. A process can import sibling modules and regular packages with
`__init__.py`, as well as modules in `/home/user` and `/usr/lib`. Built-in and
frozen modules take priority. Source imports use the same file permissions as
the caller. See the [file API](application-api.md).

## Build and execution

- `runtime/cpython/build.sh` checks SHA-256 digests for CPython and musl 1.2.5.
  It builds a matching host interpreter for freezing, a static CPython library
  and built-in extensions. `libc.sh` builds a separate guest libc with calls into
  `platform.c`. The guest starts without any Linux runtime or host file mount.
- `tools/configure.py` stages separate supervisor and user trees. `freeze.py`
  compiles these alongside the selected standard library. It embeds marshalled
  code and module indices. `link.sh` links the user image first, then includes
  it in the supervisor. See the [build guide](build-guide.md).
- `start.c` configures isolated CPython with UTF-8, frozen modules, no site
  startup, no signal handlers and no bytecode writes. The supervisor registers
  `pyhal` and imports `kernel.main`. An unhandled supervisor exception reaches
  the native panic display with a Python traceback when formatting succeeds.
- The ring 3 runtime registers `process`. `program.c` executes a script or keeps
  a REPL namespace across statements. `user_boot.py` connects file operations
  to the supervisor through the message broker. The REPL uses PyShell line
  editing. It has no interactive readline or terminal escape support.
- Each process has its own mutable CPython state, stack, TLS and allocator.
  The scheduler saves and restores FS base, x87 and SSE state. Read-only code
  and module data are shared. [Process memory](processes.md) can grow on demand.
  The supervisor uses a separate 64 MiB arena. `pyhal.heap_usage()` counts
  mapped allocator pages including retained memory. GC callbacks time collections.

## Compatibility limits

This is a static port. Floating-point arithmetic, Unicode strings, exceptions,
f-strings, `decimal`, `math`, `json`, `statistics`, `dataclasses` and SHA-256 work.
A frozen module may still rely on unavailable OS facilities. PyOS implements a
subset of `os` and file methods. For example, `Path.read_text` and
`Path.write_text` work while directory enumeration via `os.scandir` is unavailable.
Standard input redirection uses `fd.read(0, n)`. The desktop displays printable ASCII.

The static port delegates pip to the `python3` runtime. Use `python3` for
shared extensions, threads and sockets. Use `qt` for PySide6 widgets.
Subprocesses and X11 remain unsupported.
Unsupported libc operations generally return an error. Signal handling and
some identity calls have only single-user startup stubs. The real-time clock
uses the initial firmware date and timer ticks. Without firmware time it starts
at the Unix epoch. Hash randomization depends on hardware randomness and falls
back to seed zero on unsupported virtual CPUs. Use trusted code and test data.
