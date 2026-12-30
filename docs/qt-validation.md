# PyOS 26.0 desktop and runtime validation

On December 18, 2026, a clean Debian build produced the 26.0 ELF, boot disk,
ISO and Windows ZIP. The boot artifacts identify the build input manifest as
`52fffef19aa0c23361756bf701cc7e3a00f74c99f59c9e8dd80d168a7201ba36`.
The guest runs PyKernel with CPython 3.13.5 and the application bundle enabled.
The test harness, test targets and documentation were updated after packaging.
The display test now waits for a rendered terminal and checks its session output.

## What ran

- 46 host unit tests and 616 boot checks passed. The boot suite covered
  diagnostics and intentional faults. The run also covered the source audit,
  debug checks, storage, persistence, process isolation and recovery.
- The Qt and classic desktops each passed six boots, including ISO, disk,
  800×600 through 1920×1080 and a 1024×768 TCG run. Each opened a terminal,
  accepted `version` through emulated input, closed the window and shut down.
  Classic-client stress testing included 60 seconds idle. The native allocator
  reported 21,241,856 bytes before and after the test.
- In the Qt guest, all eight apps presented frames. The test applied a wallpaper,
  ran a Python expression in PyTerminal and saved text through PyEdit.
  One PySide6 script showed two windows under one PID. Closing one left the
  other alive. A compiled Xlib client redrew on a click and exited on a key.
- Four Python worker threads reported guest CPU IDs 0, 1, 2 and 3 via
  `sched_getcpu`. This tests dispatch. CPython still uses its GIL.
  A Python child printed 42, shell `cat` returned piped input and
  `false` returned status 1.
- The guest reached local HTTP servers over IPv4 and IPv6 through QEMU.
  The host IPv6 endpoint was `::1`. Internet IPv6 remains unverified.
  The guest also resolved PyPI, received HTTP 200 over TLS and installed
  `packaging==25.0`. A native `ujson` wheel loaded and encoded a list after
  a reboot with disposable persistent storage.

## Native Windows QEMU

The extracted ZIP booted in Windows QEMU. Keyboard input opened Settings
and filtered its pages to Mouse. A separate `Launch-PyOS.bat --network
--serial --no-data` boot downloaded the CPython 3.13 x86-64 native wheel
`ujson==5.10.0` from PyPI, imported it, printed `5.10.0` and shut down cleanly.
No existing home disk was attached to the test VMs.

![Settings on Windows](screenshots/desktop-qt-settings-windows.png)
![Mouse search](screenshots/desktop-qt-search-windows.png)
![Two windows in one Qt process](screenshots/desktop-qt-multiple.png)
![Xlib demo](screenshots/desktop-x11.png)

## Scope

The Qt offscreen bridge provides eight top-level window slots across
workspaces. X11 is a separate local core protocol subset. Many X extensions,
general POSIX process control and arbitrary binary packages remain unsupported.
See [the application guide](application-runtime.md) for examples and limits.
