# Python applications on PyOS 26.0

Open PyTerminal. Type `qt` or choose **Qt / Fingerprint** from the launcher.
Edit the text and click **Calculate**. A Python worker thread computes the
SHA-256 digest. PySide6 widgets display the result.

## Two CPython environments

| Command | Use |
|---|---|
| `python` | Static PyOS interpreter with the PyOS modules, frozen library and guest source imports. |
| `python3` | Dynamically linked CPython 3.13 with shared extensions, ctypes, threads and sockets. Ctrl+D exits the interactive prompt. |
| `pip`, `python3 -m pip`, `python -m pip` | The bundled pip installs into `/home/user/packages` for `python3` and `qt`. |
| `qt /home/user/demo.py` | Run a PySide6 widget script from the desktop. |
| `netinfo` | Show the adapter, addresses and packet counters, or the offline status. |

Try these commands on a full image without a network connection.

```sh
python3 -c "import ctypes, ssl, os; print(os.uname(), ctypes.CDLL('libm.so.6'), ssl.OPENSSL_VERSION)"
python3 -c "import threading; t=threading.Thread(target=print,args=('worker ran',)); t.start(); t.join()"
pip --version
pip install --no-index /wheels/packaging-25.0-py3-none-any.whl
python3 -c "import packaging; print(packaging.__version__)"
```

A writable FAT32 home disk preserves installed packages across shutdown.
In RAM sessions they disappear at shutdown. Use a disposable disk for experiments.
Do not install a second copy of Qt or PySide6 over the bundled bindings.

## Network access

The launcher defaults to offline. On Windows run `.\Launch-PyOS.bat --network`.
Add `--no-data` for a disposable session. The Linux launcher accepts
`python3 tools/run.py --network` or `make run NETWORK=1`. In the guest, try

```sh
netinfo
python3 -c "import urllib.request as u; print(u.urlopen('https://pypi.org/simple/packaging/', timeout=10).status)"
pip install --only-binary=:all: packaging==25.0
```

The VirtIO NIC uses QEMU user networking with 10.0.2.15/24, gateway 10.0.2.2
and DNS 10.0.2.3. PyOS polls split queues and runs lwIP in the supervisor.
The socket interface covers outbound TCP and connected UDP, with 20 endpoints
system-wide. IPv6, DHCP, listening servers and general socket options remain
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

The bridge uses the Qt offscreen platform plugin, a timer and three PyOS
system calls. It copies RGB32 frames into the compositor and delivers pointer,
basic key and ASCII text input. It supports one visible top-level QWidget
per process with `QApplication.exec()`. Fixed-size layouts can scale. Multiple
top-level dialogs, native menus, clipboard integration, OpenGL, Qt Quick,
WebEngine, X11 and Wayland remain unsupported. The included bindings cover
QtCore, QtGui and QtWidgets. The application runs inside the VM.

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

Threads have saved general registers, TLS, x87 and SSE state. The broker
schedules up to 32 threads per process on the boot CPU using timer preemption,
clone, futex waits and wakeups. They share mappings and descriptors. The static
PyOS process scheduler continues to use the other CPUs. The application address
window is 256 MiB. Physical memory backs it in 2 MiB increments with 4 KiB page
permissions. Writable executable mappings are rejected. Writes are confined to
`/tmp` and `/home/user` with a 4 MiB file limit. The home directory is shared.

This is a development ABI. Some signal, permission and metadata calls have
startup stubs. Fork, exec, subprocess builds, arbitrary executables and full
POSIX semantics are unavailable. Prefer small pure Python wheels. Native
extensions require compatible CPU instructions, libraries, system calls and
memory limits. A compatible wheel tag alone does not guarantee success.
Use trusted code. The application broker and network stack are experimental.

## Build and validate

Use Debian 13 amd64, `make deps` and `make image`. The build uses Debian's
installed Python 3.13 standard library, libpython and shared dependencies,
downloads the Qt and pip packages with apt and checks the example wheel and
lwIP archive by SHA-256. The exact Debian package versions and notices are in
`dist/licenses/APPS.txt`. Rebuild in a clean checkout to refresh cached
packages. Review third-party notices and corresponding source requirements
before redistributing binaries. `make image APPS=0` omits the application tree.
Allow 1536 MiB guest RAM and use a CPU with NX and RDRAND.

`make test-apps` uses disposable storage, a loopback HTTP server and QEMU input
events. It checks dynamic imports, concurrent threads, interactive input,
a persistent pip install, outbound TCP, the included Qt application and
a separate user-written widget script. It needs no PyPI connection at test time.
