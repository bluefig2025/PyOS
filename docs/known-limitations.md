# Known limitations

- QEMU Q35/OVMF x86-64 with one active CPU is the tested hardware target. Secure
  Boot, physical machines, dynamic ELF relocation, GOP bitmask/palette modes and
  framebuffers above 4 GiB are unsupported. The kernel must load at 64 MiB.
- Only conventional RAM below 4 GiB is allocatable; firmware/boot service pages
  are retained. The physical allocator is monotonic and cannot free pages. Its
  map has 256 region slots. The boot map buffer is 128 KiB.
- Supervisor-only broad RWX identity mapping, no guard/null protection, separate
  process address spaces, ring 3, syscalls or security sandbox. All Python shares
  privilege and a 64 MiB GC heap. No native extension loader.
- Cooperative generator tasks run at safe polling points. A non-yielding Python
  program can block all Python services. IRQs still update ticks/queue input;
  input ring overflow drops new bytes. There is no APIC or SMP initialization.
- PIT-derived milliseconds have 10 ms resolution and divisor drift. No wall-clock,
  RTC calibration or persistent time. Python floats and true division are disabled.
- RAM VFS stores text, not binary streams; no persistence, block drivers, POSIX
  descriptors, permissions, timestamps, hardlinks/symlinks or directory-tree moves.
  All RAM files disappear on reboot. The firmware ESP is not mounted at runtime.
- PS/2 translated Set 1 and ASCII only; no USB, international layouts, keyboard
  LEDs, Pause/PrintScreen sequence support or hotplug. Console line editing has a
  logical cursor but renders it at line end; wrapping/history redraw is basic.
- The shell has no pipelines, redirection, globbing, jobs, POSIX scripts, command
  substitution or assignment syntax. Interactive REPL block support is basic.
- Native diagnostics, imports' ordinary print and traceback output are serial
  only. In text mode PyShell also writes to GOP. During a graphical session PyCompositor owns GOP.
- Reset/poweroff are Q35 register mechanisms, not general ACPI discovery. Other
  platforms may reject shutdown; reset failure panics rather than claiming success.
- No persistent storage, package manager, network stack, audio, restricted userspace or Linux binary compatibility.

These are explicit development-release boundaries. Future roadmap entries are
not implemented features. See the final report for the tested acceptance scope.

## Desktop boundaries and observed issues

- The 64 MiB GC heap includes surface buffers, documents and Python objects.
  Eight windows is the registry limit. Many large windows, large documents or
  undo histories can exhaust the heap earlier. There is no swap.
- Direct 32-bit software rendering with opaque windows, boot-time mode selection,
  fixed sizes for controls, printable ASCII font masks and no general alpha layers.
  Sustained frame rates depend on VM load. Individual timings have 10 ms granularity.
- The mouse uses three buttons without wheel negotiation. Input bursts can be
  lost before PyOS sees them. A single QMP batch of 24 key pairs delivered only
  eight in a diagnostic run. The paced six-pair batches in the stress test passed.
- The terminal uses PyShell with bounded scrollback, without a PTY or full ANSI
  emulation. Ctrl+C clears pending input. Long synchronous code can stall all windows.
  Use PyTerminal or text mode for interactive Python. Avoid blocking interactive
  commands on the desktop diagnostic serial channel.
- PyEdit provides plain text with bounded undo, no highlighting and no file
  conflict detection between windows. PyFiles requires Refresh for external
  changes. Clipboard contents are session-local. The panel displays uptime.
  PyTop has no CPU utilization accounting.
- All applications can import privileged interfaces. Guest loss of data,
  hangs or crashes remain possible. A short QEMU soak cannot establish long-term
  stability or physical hardware compatibility.
