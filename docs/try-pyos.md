# Explore PyOS 26.0

Start with the [live desktop](../README.md). These examples cover Python, Unix tools and the privileged test console.

## Unix tools, X.Org and free-threaded Python

Start the full image with `.\Launch-PyOS.bat --cpus 4`. Press Ctrl+Alt+T.
Run `tty`, `id` and `xwininfo -root -tree` to inspect the session. Run
`xclock`, `python3 -m pulse` or `glxgears` on the same display.

Try these commands in PyTerminal. `python3t` uses the separate CPython 3.13t ABI.
The bundled Qt desktop uses `python3`.

```sh
python3t -c "import sys; print(sys._is_gil_enabled())"
sh -c 'seq 1 21 | grep 1 | wc -l'
pip install --no-index --find-links=/wheels msgpack xxhash markupsafe regex
```

See [Unix runtime validation](unix-validation.md) and the
[application guide](application-runtime.md) for supported interfaces
and current constraints.

## Run CPython inside PyOS

Open PyTerminal and enter `python` for the interactive prompt. Ctrl+D returns to the guest shell.

```sh
python --version
python -c "import sys, math; print(sys.implementation.name, sys.platform, math.sqrt(2))"
```

The [CPython port](runtime-port.md) supports floating point, a frozen standard library and guest Python source imports. Use `python3` for shared libraries, threading and pip. Enter `qt` to open the PySide6 Fingerprint app. QEMU provides outbound networking by default. For an offline VM, use `.\Launch-PyOS.bat --offline`, `python3 tools/run.py --offline` or `make run NETWORK=0`.

[Application runtime, pip and Qt examples](application-runtime.md)

![Qt in PyDesktop](screenshots/desktop-qt-terminal.png)

[26.0 Qt and system tests](qt-validation.md) · [Earlier application runtime validation and Windows capture](application-validation.md) · [Earlier CPython port validation](cpython-validation.md)

## Try multicore scheduling

The launcher starts two virtual CPUs. Choose one through eight with
`.\Launch-PyOS.bat --cpus 4`. In PyTerminal, run `cat /proc/cpuinfo` to
see online CPUs and their user-mode timer counts. Open a few applications
and open PyTop. Each app has its own address space. Two long-lived
processes decode input and prepare storage commands.

## Try isolated Python processes

Use the privileged PyShell console. Run `spawn -c "while True: pass"` twice and check `ps`.
Both processes get CPU time even though neither yields. Run `python -c "print(6*7)"`
or keep working in PyEdit. Use `kill PID` then `wait PID` with each printed PID,
or select each process in PyTop and choose **End process** and then **Reap**.

![PyTop with two independently scheduled processes](screenshots/desktop-processes.png)

See the [process guide](processes.md) for limitations and [Python API](application-api.md)
for the restricted runtime. The system console remains privileged.

**Kernel recovery** — Save your work before using `panic` in the trusted PyShell console. The [panic console](screenshots/desktop-panic.png) waits
for your choice when recovery is available. **F5** starts a fresh kernel
inside the same VM. **Esc** leaves it halted. There is no automatic
restart. Unsaved work and RAM files are lost on restart.
See [PyShell](shell.md#deliberate-kernel-panic).

## Try the desktop

Click **PyOS** or press **Super** to search for an app. Use **Alt+Left** and **Alt+Right** to tile two windows. Click a number on the panel to change workspaces. See the [desktop guide](desktop-guide.md) for the full controls.

![PyEdit and PyTerminal side by side](screenshots/desktop-workspaces.png)

1. Open PyEdit, type `print(6*7)` and set the path to `/home/user/demo.py` and press Ctrl+S.
2. Open PyFiles, click Home and open the script. The Disks button opens PyDisk.
3. Check PyDisk for a writable home volume, then run `python /home/user/demo.py`.
4. Change the wallpaper in PySettings. Shut down, relaunch with the same disk and run the script again.

**Only a mounted writable data volume saves changes across boots.** The live system reads application files from the ISO. Other writable paths use RAM. Use trusted code in a disposable VM. The administrator console, desktop service, device transports and `kpython` retain kernel privilege. Normal `python` programs have separate address spaces. Back up your disk while the VM is off.

![Running the saved script after a fresh boot](screenshots/desktop-persistence-boot2.png)

## Inside PyOS

| Source | Responsibility |
|---|---|
| `boot/uefi`, `hal`, `runtime/cpython` | Loader, machine operations, [interrupts](interrupt-architecture.md) and freestanding CPython 3.13.5 port |
| `kernel`, `drivers` | [PyDriver](driver-framework.md), [PCI](pci-subsystem.md), [ACPI](acpi-subsystem.md), [DMA](dma-subsystem.md), [block devices](block-device-api.md) and [PyFS](vfs-architecture.md) |
| `userspace`, `libraries/pyos`, `libraries/user` | PyInit, [shell](shell.md), utilities and [file descriptors](file-descriptors.md) |
| `graphics`, `pyinput`, `gui`, `desktop`, `applications` | Drawing, events, windows and [eight applications](graphical-applications.md) |
| `tools`, `scripts`, `tests` | Build, launch, packaging and validation |

Read the [driver guide](driver-development-guide.md), [Unix compatibility notes](unix-compatibility.md) and [roadmap](roadmap.md). First-party source is [MIT licensed](../LICENSE). See [third-party notices](../THIRD_PARTY_NOTICES.md) for runtime, font, loader and reference information.
