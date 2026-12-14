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

The shell's REPL uses MicroPython `eval`/`exec`, retaining its own namespace and
accepting indented blocks terminated by a blank line. Ctrl-D returns to the shell;
it does not destroy the kernel interpreter. Application invocations get a fresh
globals dictionary while imported modules, kernel state and privilege are shared.
Uncaught boot exceptions print a real MicroPython traceback to serial, followed
by a native panic. Recoverable application errors return shell status 1.
