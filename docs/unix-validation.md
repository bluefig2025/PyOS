# PyOS 26.0 Unix runtime validation

Built on December 18, 2026 from input manifest
`22637174a17824ff5393beee8cde750a11eccaedab046ed279b69e1d273a5bf0`
in a clean directory with a cached CPython toolchain. The ELF, IMG, ISO and
Windows ZIP keep version 26.0. The Windows archive SHA-256 is
`db33a0eeca58daa16134a4742a4a5ead1f9b8623ad8f657efb0e5a2a238537d6`.
The screenshots and validation report were produced after packaging.

## Results

All 18 regression groups passed. The separate public IPv6 check timed out.
The clean build passed 46 host unit tests, 616 boot checks, source audit,
debugger startup, application tests, storage and persistence, stress, Qt and
classic desktop input, workspaces, process isolation and multicore tests.
Both desktops passed six boot configurations through 1920×1080, including
software emulation at 1024×768. After the 60-second idle test, native
allocator usage matched the initial 21,241,856 bytes.

| Guest test | Observation |
|---|---|
| CPython 3.13.5t | `sys._is_gil_enabled()` returned `False` and four threads observed guest CPU IDs 0, 1, 2 and 3. This does not measure speedup. |
| Compatible native wheels | Installed and exercised msgpack, xxhash, MarkupSafe and regex with CPython 3.13. The existing ujson test loaded its shared object after reboot. A separate cp313t MarkupSafe install worked with the GIL disabled. |
| Processes | Delivered and masked SIGUSR1, observed the pending signal and returned to Python. A new session leader terminated with return code −15. The dash pipeline `seq 1 21 \| grep 1 \| wc -l` returned 12. |
| Files | Checked umask, link counts, truncation, positioned I/O and reading the old inode through an open descriptor after unlink and path reuse. These checks used RAM storage. |
| IPC | Tested socket pairs, epoll, select, named Unix stream connections, accept, half-close, EOF and shared memory. |
| X.Org | Xvfb 21.1.16 on display `:1` reported 23 extensions. The desktop captured the root through MIT-SHM. XTEST delivered a mouse click and keyboard exit to a native Xlib client. Closing and restarting sessions left no X processes, bound sockets or shared segments behind. |
| Qt and GLX | The default PySide6 desktop passed its app tests. Fingerprint also opened through XCB inside X.Org. Mesa softpipe reported OpenGL 3.3. Two captures of `glxgears` differed by 26,820 framebuffer bytes. |
| Windows QEMU | Booted the verified ZIP, opened X.Org through PyTerminal, ran `python3t` and a shell pipeline through the batch launcher, and shut down. The existing home disk was never attached. |

## Windows software emulation

An earlier test left a request queued while the server slept in epoll.
The updated kernel tracks Unix socket writes across polling calls. A
regression test drains a socket and writes again before the next
edge-triggered wait. The test requires a new event and checks that a
second wait with no intermediate write returns no duplicate event.

![X.Org launched from PyTerminal in Windows QEMU](screenshots/desktop-xorg-windows.png)

## External IPv6 remains unverified

The dual-stack guest delivered HTTP 200 over IPv6 to a local host service
through `fec0::2`. Public DNS, HTTPS and pip succeeded over IPv4. A separate
AF_INET6 TCP probe to `[2606:4700:4700::1111]:443` timed out in QEMU under
both Debian and Windows. Neither host had an IPv6 default route. Direct IPv6
connection attempts on the hosts also failed. No host routes, firewall or
tunnel configuration were changed. On a host with working public IPv6, run
`make test-ipv6-live`. It requires an IPv6 HTTPS response with certificate
verification and cannot fall back to IPv4.

## How to reproduce

Run `make test-unix` for the new kernel, application and X.Org checks.
`make test-apps` covers the existing application suite. See the
[application guide](application-runtime.md) for commands, dependencies,
ABI differences and current limits. PyOS still uses its own kernel.
It provides selected Linux x86-64 interfaces and is not POSIX certified.

![Native X clients](screenshots/desktop-xorg.png)
![OpenGL software rendering](screenshots/desktop-xorg-glx.png)
![Qt using XCB](screenshots/desktop-xorg-qt.png)

## Windows checkout handoff

The checkout had a running VM when the corrected disk was built. Its boot
image was locked. The replacement was staged beside it with a `.next` suffix.
After shutting down that VM, the checkout launcher verifies the staged
image against `dist/SHA256SUMS` and the installed image against its recorded
base checksum. It preserves the former disk as `.previous`. A disposable
Windows fixture tested both lock refusal and successful replacement.
This launcher adjustment was made after packaging. The standalone ZIP
already contains the corrected disk and needs no staged update.
