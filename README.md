# PyOS 0.2.0 · Graphical Desktop Update

PyOS is an independent, bare-metal, Python-first operating system for x86-64 UEFI.
It boots its own kernel on QEMU Q35, enters MicroPython and draws PyDesktop
directly into the firmware framebuffer. PyShell, the editor and the file
manager work on the same RAM filesystem.

![PyEdit over PyTerminal on the running PyOS guest](docs/screenshots/desktop-multiple-windows.png)

[Desktop guide](docs/desktop-guide.md) · [11 guest screenshots](docs/screenshots/README.md) ·
[Implementation report](docs/implementation-report-0.2.0.md) · [Known limitations](docs/known-limitations.md)

## Run on Windows

1. Install [QEMU for Windows](https://www.qemu.org/download/#windows) with the x86-64 emulator, SDL and EDK2 firmware. Use its default installation directory or add QEMU to your PATH.
2. Extract the entire `PyOS-0.2.0-Windows-x86_64.zip` release package. If you already have the source checkout, put the matching `PyOS-0.2.0-x86_64.img` in `dist\`.
3. Double-click **[Launch-PyOS.bat](Launch-PyOS.bat)**. This starts the graphical desktop directly in Windows. No WSL, Python or administrator privileges are needed to launch it.

The launcher uses Q35 UEFI, one virtual CPU, 512 MiB RAM and a read-only disk.
It tries Windows Hypervisor Platform first and falls back to software emulation.
To force software emulation, run `./Launch-PyOS.bat --tcg` from PowerShell.
Press **Ctrl+Alt+G** to release captured input. Use **System → Shut down** to exit.
The console shows boot diagnostics. Leave it open while the guest runs.

Disk images and the Windows ZIP are release assets. A Git clone or GitHub's
automatic source ZIP contains the launcher and source code only. See
[packaging instructions](docs/build-guide.md#windows-release-package) to create the Windows ZIP from a built disk.

## Run on Linux

From the repository root with the images in `dist/`, choose a launch mode.

```sh
python3 tools/run.py             # graphical disk
python3 tools/run.py --iso       # graphical ISO
python3 tools/run.py --text      # windowed text
python3 tools/run.py --serial    # headless text
```

The Linux launcher uses KVM when accessible and otherwise TCG. Add
`--resolution 1280x800` to request another GOP mode.

## Explore PyDesktop

Select **PyOS** or press **Super** to open the launcher. Drag a title bar to move a
window. Use **System → Exit desktop** for PyShell and `startdesktop` to return.
Try saving a script in PyEdit, browsing it in PyFiles, then running
`python /home/user/demo.py` in PyTerminal.

**Reboot and shutdown erase all RAM files and settings.** Use trusted code only.
Applications share one privileged interpreter. Use a disposable QEMU VM.

![PyTop reporting live memory and scheduler data](docs/screenshots/desktop-system-monitor.png)

## Build and verify in Debian

```sh
git submodule update --init runtime/micropython
make deps                # only for missing system packages, uses sudo
make JOBS=6 image        # build EFI loader, ELF, GPT disk and UEFI ISO
python3 tools/run.py     # or make run-desktop to rebuild first
make test test-input test-graphics
IDLE_SECONDS=180 make release
(cd dist && sha256sum -c SHA256SUMS && sha256sum -c SCREENSHOTS.sha256)
```

Ordinary builds use the pinned submodule and checked-in artwork and font data.
No network or root access is needed after dependency setup. Image generation
creates fresh filesystem metadata, so rebuilding changes the release hashes.
See the [build guide](docs/build-guide.md), [test strategy](docs/testing.md) and
[desktop test procedures](docs/desktop-testing.md).

## Source guide

| Directory | Role |
|---|---|
| `boot/uefi`, `hal` | EFI loader, machine interfaces, memory and IRQ handling |
| `runtime/ports/pyos`, `runtime/micropython` | Freestanding port and pinned upstream runtime |
| `kernel`, `drivers`, `userspace`, `libraries/pyos` | Python services, device policy, PyInit, PyShell, utilities and app APIs |
| `graphics`, `pyinput` | Surfaces, fonts, drawing, damage and device decoding |
| `desktop`, `gui`, `applications` | Compositor, window manager, controls and seven applications |
| `tools`, `scripts`, `tests`, `docs` | Build, validation and design references |
| `build`, `dist` | Ignored build outputs and packaged releases |

[Architecture](docs/architecture.md) · [Write an app](docs/application-development.md) ·
[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
