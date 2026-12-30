# Build profiles

All four builds are x86-64 UEFI ISOs and retain the version 26.0. The selected profile is visible in `cat /proc/build` even in kernel-only mode.

| Profile | Startup | Contents |
|---|---|---|
| `minimal` | PyShell | Freestanding CPython, native bridge, Python drivers, VFS, console and diagnostics. No dynamic application archive |
| `core` | PyShell | Adds ELF runtime, application Python, free-threaded executable, PyInit PID 1, services, networking and Unix tools |
| `desktop` | X desktop | Adds X.Org, PyWM, Mesa, standard Qt Widgets, PySide6 and system applications. Omits the browser and WebEngine |
| `full` | X desktop | Default, adds PyBrowser and the Chromium-based Qt WebEngine stack |

~~~sh
make PROFILE=minimal DIST_DIR=out/minimal
make PROFILE=core DIST_DIR=out/core
make PROFILE=desktop DIST_DIR=out/desktop
make PROFILE=full DIST_DIR=out/full
make test-boot PROFILE=desktop DIST_DIR=out/desktop
~~~

With the same `DIST_DIR` the last profile replaces the published ISO. The per-profile build intermediates remain separate. `APPS=0` is a legacy spelling for the minimal profile. The minimal RAM menu entry can also boot the frozen recovery system from the full ISO. Core and minimal images use a text session. Classic framebuffer support remains available as a recovery path.
