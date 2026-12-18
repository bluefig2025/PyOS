# PyOS 26.0

PyOS is an independent x86-64 UEFI operating system. PyKernel runs CPython 3.13.5 on bare metal and draws the desktop into the firmware framebuffer. Its native window manager supports four workspaces, tiling and a searchable launcher. Python drivers discover PCI devices, issue VirtIO and AHCI DMA requests and store files in a FAT32 home directory.

![PyDesktop launcher and dock](docs/screenshots/desktop-launcher.png)

[Start using persistent storage](docs/persistent-storage-guide.md) · [Desktop guide](docs/desktop-guide.md) · [Guest gallery](docs/screenshots/README.md) · [Desktop update](docs/desktop-update-0.3.1.md) · [Limitations](docs/known-limitations.md)

**Development version** stays at `26.0` until the project owner requests a change. See the [capability roadmap](docs/roadmap.md) for the next steps.

## Windows

Install [QEMU for Windows](https://www.qemu.org/download/#windows) with the x86-64 emulator, SDL and EDK2 files. Extract the **entire** `PyOS-26.0-Windows-x86_64.zip` package. A Git checkout or automatic GitHub source ZIP needs separately built images under `dist`.

Double-click [Launch-PyOS.bat](Launch-PyOS.bat) for a RAM session or run the following once from PowerShell in the extracted folder to create a persistent disk and boot.

```powershell
.\Launch-PyOS.bat --create-data
```

The launcher reuses `data\home.img` on later launches. It runs natively on Windows, uses TCG by default, and keeps the system image read-only. Use `--tcg` for software emulation or `--no-data` for a temporary session. Press Ctrl+Alt+G to release input. Choose **Power → Shut down** to flush storage. Leave the console open until QEMU exits.

For a wider desktop, run `.\Launch-PyOS.bat --resolution 1280x800`. The default is 1024×768. Saved themes and wallpapers carry over. To see the new wallpaper, click the gear and choose **Flow**.

## Run CPython inside PyOS

Open PyTerminal and enter `python` for the interactive prompt. Ctrl+D returns to PyShell.

```sh
python --version
python -c "import sys, math; print(sys.implementation.name, sys.platform, math.sqrt(2))"
```

The [CPython port](docs/runtime-port.md) supports floating point, a frozen standard library and guest Python source imports. Use `python3` for shared libraries, threading and pip. Enter `qt` to open the PySide6 Fingerprint app. Run `.\Launch-PyOS.bat --network` to enable outbound IPv4. Networking defaults to off.

[Application runtime, pip and Qt examples](docs/application-runtime.md)

![PySide6 running in PyDesktop](docs/screenshots/desktop-qt.png)

[Application runtime validation and Windows capture](docs/application-validation.md) · [Earlier CPython port validation](docs/cpython-validation.md)

## Try multicore scheduling

The launcher starts two virtual CPUs. Choose one through eight with
`.\Launch-PyOS.bat --cpus 4`. In PyTerminal, run `cat /proc/cpuinfo` to
see online CPUs and their user-mode timer counts. Open a few applications
and run `ps`. Each window has a PID and private memory. Two long-lived
processes decode input and prepare storage commands.

## Try isolated Python processes

Open PyTerminal. Run `spawn -c "while True: pass"` twice and check `ps`.
Both processes get CPU time even though neither yields. Run `python -c "print(6*7)"`
or keep working in PyEdit. Use `kill PID` then `wait PID` with each printed PID,
or select each process in PyTop and choose **End process** and then **Reap**.

![PyTop with two independently scheduled processes](docs/screenshots/desktop-processes.png)

See the [process guide](docs/processes.md) for limitations and [Python API](docs/application-api.md)
for the restricted runtime. The system console remains privileged.

**Kernel recovery** — Save your work before using `panic` in PyTerminal
or PyShell. The [panic console](docs/screenshots/desktop-panic.png) waits
for your choice when recovery is available. **F5** starts a fresh kernel
inside the same VM. **Esc** leaves it halted. There is no automatic
restart. Unsaved work and RAM files are lost on restart.
See [PyShell](docs/shell.md#deliberate-kernel-panic).

## Try the desktop

Click **PyOS** or press **Super** to search for an app. Use **Alt+Left** and **Alt+Right** to tile two windows. Click a number on the panel to change workspaces. See the [desktop guide](docs/desktop-guide.md) for the full controls.

![PyEdit and PyTerminal side by side](docs/screenshots/desktop-workspaces.png)

1. Open PyEdit, type `print(6*7)` and press Ctrl+S. Append `demo.py` to `/home/user/`.
2. Open PyFiles, click Home and open the script. The Disks button opens PyDisk.
3. Run `mount` in PyTerminal. Look for `/home fat32 rw`, then run `python /home/user/demo.py`.
4. Change the wallpaper in PySettings. Shut down, relaunch with the same disk and run the script again.

**Only a mounted writable data volume saves changes across boots.** The rest of the root filesystem lives in RAM. Use trusted code in a disposable VM. The shell, compositor, device transports and `kpython` retain kernel privilege. Normal `python` programs have separate address spaces. Back up your disk while the VM is off.

![Running the saved script after a fresh boot](docs/screenshots/desktop-persistence-boot2.png)

## Debian or WSL

```sh
make deps                       # only if packages are missing, uses sudo
make JOBS=6 image
python3 tools/data_disk.py      # once, refuses an existing data/home.img
python3 tools/run.py --data-disk data/home.img
```

Use `python3 tools/run.py --iso` for the bootable ISO, `--text` for a windowed console or `--serial` for headless text. QEMU uses Q35, two virtual CPUs by default (`CPUS=4` selects four), 1536 MiB RAM and KVM where accessible, otherwise TCG.

```sh
make test test-graphics test-input test-storage
IDLE_SECONDS=60 make release
(cd dist && sha256sum -c SHA256SUMS && sha256sum -c SCREENSHOTS.sha256)
```

See [building and packaging](docs/build-guide.md), [storage tests](docs/storage-testing.md) and [desktop tests](docs/desktop-testing.md). The first build downloads and verifies CPython and musl, then caches them under `~/.cache/pyos`. Ordinary builds use the pinned runtime and checked-in font masks and icons. Fresh GPT identifiers and FAT timestamps change checksums between builds.

## Inside PyOS

| Source | Responsibility |
|---|---|
| `boot/uefi`, `hal`, `runtime/cpython` | Loader, machine operations, [interrupts](docs/interrupt-architecture.md) and freestanding CPython 3.13.5 port |
| `kernel`, `drivers` | [PyDriver](docs/driver-framework.md), [PCI](docs/pci-subsystem.md), [ACPI](docs/acpi-subsystem.md), [DMA](docs/dma-subsystem.md), [block devices](docs/block-device-api.md) and [PyFS](docs/vfs-architecture.md) |
| `userspace`, `libraries/pyos`, `libraries/user` | PyInit, [shell](docs/shell.md), utilities and [file descriptors](docs/file-descriptors.md) |
| `graphics`, `pyinput`, `gui`, `desktop`, `applications` | Drawing, events, windows and [eight applications](docs/graphical-applications.md) |
| `tools`, `scripts`, `tests` | Build, launch, packaging and validation |

Read the [driver guide](docs/driver-development-guide.md), [Unix compatibility notes](docs/unix-compatibility.md) and [roadmap](docs/roadmap.md). First-party source is [MIT licensed](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for runtime, font, loader and reference information.
