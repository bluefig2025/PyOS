# Bare-metal MicroPython port

Upstream commit: `ecfdd5d6f9be971852003c2049600dc7b3e2a838`, the commit behind the
annotated `v1.24.1` tag. Upstream is unmodified. The PyOS port lives separately in
`runtime/ports/pyos`, and links the core directly into the freestanding kernel.
It is not the Unix port. See [MicroPython's porting guide](https://docs.micropython.org/en/latest/develop/porting.html)
for upstream hook conventions; implementation is compiled against the pinned revision.

Runtime startup establishes a 1 MiB bounded stack and a separately reserved 64 MiB
GC heap. Collection uses upstream's x64 callee-save register and stack scanner,
not merely a local stack pointer approximation. Runtime callback references for
VFS read/stat/open are registered GC roots. The port supplies UART output and input,
PIT-derived monotonic time, rounded delays, import stat, source lexer and `open`.
The minimal libc comes from MicroPython's MIT-licensed string0 and printf code;
no host libc is dynamically or statically linked into the kernel.

Built-in `pyhal` provides kernel-only primitives. Higher-level API and kernel
modules are frozen at build time. `mpy-cross` runs on the build host only. Frozen
long integers use 32-bit MPZ digits matching the target. The VFS mounts callbacks
after runtime startup; module lookup before this point searches frozen modules.
Subsequent Python source imports search the VFS through `sys.path`. `open` supports
positional path/mode parameters and text `r`, `w`, `a`; byte access is separate through [session descriptors](file-descriptors.md).

Enabled: source compilation, exceptions, generators, arbitrary-size integers, GC,
basic strings/containers, `sys`, source imports and frozen bytecode. Disabled:
floating point, native emitters, threads, networking, `os` and general `io`.
There is no CPython ABI, extension loader, full standard library, multiprocessing,
or POSIX emulation. `/` on integers requires floating point and is unavailable;
use `//` where integer division is intended. Modules may behave differently from
CPython; application portability requires tests, not assumptions.

## User runtime

The build compiles the same pinned MicroPython source a second time under
`runtime/ports/process`. Its statically linked image has a fixed entry point
and linker-defined heap start. The kernel embeds the binary as read-only
data and creates a private copy per PID. Each instance initializes its own
interpreter, stack scanner and GC pool. This port omits the supervisor's
kernel modules, VFS hooks and hardware module. It freezes a separate set of
user libraries, widgets, applications and protocol handlers. Imports outside
that set are disabled. The small user `os` module delegates to `uapi`. It reaches the kernel through
a small interrupt-based interface. See [processes](processes.md) for memory
layout, scheduling and limits, and the [application API](application-api.md)
for Python examples.

The isolated REPL sleeps while waiting for statements. Ordinary user exceptions
return through the process output channel. Uncaught supervisor boot exceptions
still print a serial traceback and end in a native panic.
