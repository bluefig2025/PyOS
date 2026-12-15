# PyOS 26.0 process validation

A clean build of source commit `e886471` passed `IDLE_SECONDS=60 python3 tools/report.py`
under Debian. The Windows test used the ZIP from this same build.

## Multitasking and isolation

A Python loop and a native user-mode loop both ran without yielding while
a third program printed 42. Unsaved PyEdit text survived. The measured
increases in timer preemptions were 41 and 40 under KVM, and 81 each under
TCG. These counts depend on timing.

Both runs checked private heaps at identical virtual addresses. Accessing
supervisor memory, writing executable code, executing the stack and reading
the guard page produced page faults with error codes 5, 7, 21 and 4
respectively. The offending process exited and the desktop stayed usable.
Invalid syscall buffers were rejected.

Tests also covered Ctrl+C, the interactive prompt, redirected input, the
8192-byte output cap, restricted imports, heap exhaustion, filling all 12
slots, killing and collecting processes, rejecting stale PIDs and recovering
physical memory after repeated launches.

## Regression checks

- 43 Python unit tests, native ABI and physical allocator checks passed.
- 318 boot checks covered disk and ISO boots, software emulation and kernel
  fault diagnostics. GDB checks and five display modes passed.
- 119 desktop checks, 52 workspace checks, storage and persistence tests,
  desktop stress and a 60-second idle run passed.
- On Windows, `Launch-PyOS.bat --serial --no-data` booted the extracted
  package in QEMU. With two busy PIDs, a third program printed 42. The
  protected read faulted, both busy jobs were killed and collected, the
  guest reported PyOS 26.0 and shutdown synchronized storage. The automated
  serial driver sent paced input with LF line endings.

These are single-CPU VM results. Built-in desktop applications and drivers
still run in the trusted supervisor.
