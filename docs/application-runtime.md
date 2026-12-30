# Python applications on PyOS 26.0

The full image runs all built-in applications with PySide6. Select **Settings** on the panel or type `pysettings` to explore preferences. Open PyTerminal. Type `qt` or choose **Qt / Fingerprint** from the launcher.
Edit the text and click **Calculate**. A Python worker thread computes the
SHA-256 digest. PySide6 widgets display the result.

## CPython environments

| Command | Use |
|---|---|
| `python` | From PyShell, the static interpreter with PyOS modules. In the X terminal, the dynamic interpreter. |
| `python3` | Dynamically linked CPython 3.13 with shared extensions, ctypes, threads and sockets. Ctrl+D exits the interactive prompt. |
| `pip`, `python3 -m pip`, `python -m pip` | The bundled pip installs into `/home/user/packages` for `python3` and `qt`. |
| `qt /home/user/demo.py` | Run a PySide6 widget script from the desktop. |
| `python3t` | CPython 3.13 built with `--disable-gil`. Use `python3t -m pip` for the separate free-threaded ABI. |
| `sh -c 'command'` | Run Debian dash with the packaged ELF command-line tools. |
| `startx`, `x11` | Run xclock or a specified client on the current X display. |
| `x11-mini` | Run the original minimal Xlib drawing demo on display :0 when X.Org is closed. |
| `netinfo` | Show the adapter, addresses and packet counters, or the offline status. |

Try these commands on a full image without a network connection.

```sh
python3 -c "import ctypes, ssl, os; print(os.uname(), ctypes.CDLL('libm.so.6'), ssl.OPENSSL_VERSION)"
python3 -c "import threading; t=threading.Thread(target=print,args=('worker ran',)); t.start(); t.join()"
pip --version
pip install --no-index /wheels/packaging-25.0-py3-none-any.whl
python3 -c "import packaging; print(packaging.__version__)"
pip install --no-index --find-links=/wheels ujson
python3 -c "import ujson; print(ujson.__file__, ujson.dumps([1,2]))"
python3 -c "import subprocess; print(subprocess.check_output(['echo','Hello']).decode())"
```

A writable FAT32 home disk preserves installed packages across shutdown.
In RAM sessions they disappear at shutdown. Use a disposable disk for experiments.
Do not install a second copy of Qt or PySide6 over the bundled bindings.

## Network access

The Windows and Linux launchers attach a VirtIO network adapter by default
on both live and installed boots. Pass `--offline` to `Launch-PyOS.bat` or
`python3 tools/run.py` to omit it. With Make, use `make run NETWORK=0`.
Existing commands using `--network` still work. Add `--no-data` on Windows
for a disposable live session. In an online guest, try

```sh
netinfo
python3 -c "import urllib.request as u; print(u.urlopen('https://pypi.org/simple/packaging/', timeout=10).status)"
pip install --only-binary=:all: packaging==25.0
```

The VirtIO NIC uses QEMU user networking with IPv4 10.0.2.15/24, IPv6 fec0::15/64, gateways 10.0.2.2 and fec0::2
and DNS 10.0.2.3. PyOS polls split queues and runs lwIP in the supervisor.
The socket interface covers outbound TCP and connected UDP, with 20 endpoints
system-wide. IPv6 uses lwIP neighbor discovery. External IPv6 access depends on the host. DHCP, listening servers and general socket options remain
outside this subset. No host ports are forwarded. Online guests can reach the
host and other network services. Use trusted scripts and packages only.
TLS uses the firmware UTC clock, OpenSSL and Mozilla certificates from the build.
Check the clock and rebuild stale certificates if verification fails.

## Write a Qt application

Save this as `/home/user/demo.py` in PyEdit. Run `qt /home/user/demo.py`
in PyTerminal.

```python
from PySide6.QtWidgets import QApplication, QPushButton

app = QApplication([])
button = QPushButton("Click me")
button.setWindowTitle("My first Qt app")
button.clicked.connect(lambda: button.setText("Hello from PyOS"))
button.show()
app.exec()
```

To open two independent windows, create a second top-level widget, hold a
reference to it and call its `show()` before `app.exec()`. Both appear in
PyDesktop with separate input, move, resize, minimize and close actions.

On full images Qt uses XCB and its default style. The guest X.Org server
starts on `:0` at the selected resolution. PyWM manages application windows,
workspaces and the desktop controls. XTEST handles input and MIT-SHM transfers
root pixels. TCP listening is disabled. The legacy framebuffer bridge is
available with `--legacy`. See the [X desktop guide](x-desktop.md).

## Free-threaded Python and Unix tools

```sh
python3t -c "import sys; print(sys.version, sys._is_gil_enabled())"
python3t -m pip install --no-index --find-links=/wheels MarkupSafe
python3t -c "import markupsafe,sys; print(markupsafe.escape('<>'),sys._is_gil_enabled())"
pip install --no-index --find-links=/wheels msgpack xxhash markupsafe regex
sh -c 'seq 1 21 | grep 1 | wc -l'
```

The `cp313t` interpreter has its own standard library, extensions and
`/home/user/packages-t` directory. The normal `cp313` environment includes
PySide6. New binary modules must match their interpreter. An extension can
enable the GIL at import time. Check `sys._is_gil_enabled()` after imports.
The PyKernel interpreter retains its GIL.

## How it boots

UEFI reads `apps.pack` from the FAT system partition. It contains an indexed,
read-only tree with a PIE launcher, the glibc ELF interpreter, Debian amd64
shared libraries, Python modules, wheels, fonts and public certificates.
`kernel/elf.py` maps the launcher and dynamic linker into a private ring 3
address space, creates the initial stack and auxiliary vector, and handles
a subset of the Linux x86-64 syscall ABI. The dynamic linker resolves
dependencies and extension imports. The guest kernel remains PyKernel.
`sys.platform` reflects the interpreter's Linux build target. `os.uname()`
identifies PyOS. No host Python process runs application code.

## Threads, processes and packages

Each thread has saved registers, TLS, x87 and SSE state. The scheduler
dispatches runnable threads from one process on up to eight guest CPUs in
parallel. It waits for each lane to trap or yield before the supervisor
changes mappings, handles system calls or releases memory. Up to 32 threads
can share a process. The regular interpreter's GIL limits parallel Python bytecode. Use `python3t` for parallel bytecode.
Native code that releases the GIL can execute concurrently.

`subprocess.run` and `Popen` can launch the packaged Python interpreter,
`/bin/sh` and tools including echo, cat and ls. Fork shares read-only pages, copies writable private pages,
exec replaces the application image, and pipes support stdin, stdout and
stderr redirection. Creation is memory intensive. There are 64 process slots
shared with the rest of the OS. Child lifetime is tied to the parent.
The ABI uses a private copy even on the vfork path. Process groups, sessions, basic signal handlers, masks, pending signals,
alarms and signal exit codes are implemented. Signal return restores the
broker's saved context. Full siginfo/ucontext editing, real-time signal
queues, complete job control and persistent daemons remain incomplete.

Local stream sockets support bind, listen, accept, socket pairs, shutdown,
scatter/gather I/O and peer credentials. Poll, select and epoll cover basic
readiness. Edge-triggered events are sampled and can coalesce. System V
shared memory has 16 slots of up to 8 MiB, one mapping per process per
segment. Mappings survive fork and detach on exec or exit. Creator exit marks
a segment for removal. RAM files support hard links, open-unlink semantics,
positioned I/O, truncation and mode bits. FAT32 still uses path-based handles
and uses single-owner access. Additional accounts get private RAM homes.

Each ELF application gets a sparse 512 GiB virtual address space. PyKernel
allocates 4 KiB pages and page tables on demand. The archive loader shares
immutable library pages within a process family. Granting write access to a
shared private page first copies it. Writable executable mappings are rejected.

Unix socket pairs support sequenced packets, sender credentials and descriptor
passing. RAM-backed shared mappings can outlive close and unlink. PyKernel can
allocate up to 16 MiB for an empty temporary file with ftruncate. Ordinary RAM
writes retain their 4 MiB limit. Resizing an already mapped inode can detach
existing views. See [PyBrowser](pybrowser.md) for isolation and codec limits.

The pip defaults select binary wheels including CPython 3.13
manylinux x86-64 packages. The offline ujson wheel contains a real C++
extension. Other extensions may require absent system calls, CPU features
or dependencies. There is no guest compiler toolchain. Use trusted packages
and scripts on disposable or backed-up data volumes.

## Build and validate

Use Debian 13 amd64, `make deps` and `make image`. The build uses Debian's
installed Python 3.13 standard library, libpython and shared dependencies,
downloads the Qt and pip packages with apt and checks the example wheels and
lwIP archive by SHA-256. The exact Debian package versions and notices are in
`dist/licenses/APPS.txt`. Rebuild in a clean checkout to refresh cached
packages. Review third-party notices and corresponding source requirements
before redistributing binaries. `make image APPS=0` omits the application tree.
Allow 2816 MiB guest RAM and use a CPU with NX and RDRAND.

`make test-apps` uses disposable storage, a loopback HTTP server and QEMU input
events. It checks dynamic imports, scheduling on four CPUs, child processes,
persistent binary wheels, IPv4 and IPv6 connections, all eight desktop apps,
multiple windows from a single script and a native Xlib client. It needs no
PyPI connection at test time. Run `make test-desktop-boot` for the Qt and
fallback display-mode matrices. Run `make test-unix` to test the Unix and X.Org runtime. `make test-ipv6-live` explicitly requires public IPv6 connectivity and valid TLS.
