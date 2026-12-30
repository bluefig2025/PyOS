# PyOS 26.0

**PyOS is a desktop operating system built around Python.** It boots on x86-64 UEFI machines and runs its own kernel, PyKernel. The live ISO lets you try the desktop in a virtual machine without installing anything on a disk.

[Build from source](#build-from-source) · [Run on Windows](#windows) · [Release notes](docs/release-notes.md) · [Hardware support](docs/hardware-compatibility.md)

![PyOS desktop with PyTerminal and Settings running on X.Org](docs/screenshots/desktop-xmain.png)

## Try PyOS

The easiest way to try 26.0 is in **QEMU**. Use the full `PyOS-26.0-x86_64.iso` from [GitHub Releases](https://github.com/bluefig2025/PyOS/releases) when available, or [build it below](#build-from-source). The source ZIP does not contain the ISO.

For a manually configured VM, choose **Q35**, **64-bit UEFI** with Secure Boot off, **2 CPUs**, **3 GiB RAM** and **standard VGA**. Attach the ISO as a SATA CD/DVD and boot from it. Choose **Start PyOS** if the boot menu appears.

### Windows

1. Install [QEMU for Windows](https://www.qemu.org/download/#windows) with SDL and EDK2 firmware.
2. Download or clone this repository. Put the ISO in `dist\` beside the project folders. Create `dist` if needed.
3. Open PowerShell in the folder containing `Launch-PyOS.bat` and run the following command. The launcher works without WSL or Python.

```powershell
.\Launch-PyOS.bat --user --no-data
```

This starts a regular user session with temporary storage. **Double-clicking the batch file starts a guest root session** for testing and attaches `data\home.img` if present. Add `--offline` to disable networking. Press **Ctrl+Alt+G** to release the mouse.

### Build from source

Use **Debian 13 on x86-64**, either directly or in WSL2. In WSL, build under your Linux home directory. Allow at least **5 GB free** beyond the build packages and an internet connection for the first build. Other Linux distributions can use the [Docker instructions](BUILDING.md#isolated-container-on-a-linux-host).

```sh
sudo apt-get update
sudo apt-get install -y git
git clone https://github.com/bluefig2025/PyOS.git
cd PyOS
sudo bash scripts/deps.sh
make check-deps
make -j4 release
```

The result is **`dist/PyOS-26.0-x86_64.iso`**. To boot that exact file on Debian, run the following from the same directory.

```sh
sudo apt-get install -y qemu-system-x86 ovmf
python3 tools/run.py --iso
```

For Windows, copy the ISO to the Windows project's `dist` folder and use the [Windows launcher](#windows). For build profiles, offline builds and troubleshooting, see [BUILDING.md](BUILDING.md).

## Explore the desktop

| To do this | Start here |
| --- | --- |
| Open an app | Press **Super** or click **PyOS**. The numbers on the panel switch workspaces. |
| Run Python | Press **Ctrl+Alt+T** to open PyTerminal. Try `python3 -c "print(6 * 7)"`. |
| Browse system files | Open **PyFiles → System**. Read `/etc/os-release` to check the build ID. |
| Change resolution | Open **Settings → Display** on QEMU Standard VGA. Confirm the new size within 15 seconds. |
| Browse the web | Open **PyBrowser** and press **Ctrl+L**. Qt WebEngine supports JavaScript, images and WebM video. |

**Live sessions are temporary.** To keep files, set up a [home volume](docs/persistent-storage-guide.md) or follow the [virtual disk installation guide](docs/installed-system.md). Use **Power → Shut down** before closing QEMU.

## What runs underneath

PyKernel runs CPython 3.13.5. Python handles system services, device protocols and much of the Unix interface. Native code handles UEFI startup, interrupts, memory protection and context switches. The desktop uses X.Org, PyWM and Qt. PyOS can run selected Linux programs through its own system calls. It does not include a Linux kernel.

**26.0 is experimental.** Use a disposable VM for testing and browsing. The system console is privileged and the application sandbox is still under development. On an Acer Chromebook 315, the classic desktop, keyboard, touchscreen and touchpad have worked. Built-in Wi-Fi can be detected but cannot connect yet. See the [USB guide](docs/chromebook-boot.md) and [known limits](docs/known-limitations.md) before trying physical hardware.

[Desktop examples](docs/try-pyos.md) · [Architecture](ARCHITECTURE.md) · [Performance](docs/performance.md) · [Tests](docs/testing.md) · [Contributing](CONTRIBUTING.md)

PyOS source is [MIT licensed](LICENSE). Bundled software has its own [licenses and notices](THIRD_PARTY_NOTICES.md).
