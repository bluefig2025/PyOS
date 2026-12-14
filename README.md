# PyOS 0.1.0

PyOS is an independent x86-64 UEFI operating system with an embedded MicroPython
runtime and Python kernel services. It runs after `ExitBootServices`, under its own
page tables and interrupt handlers. Linux is used to compile and test it in WSL2;
Linux is not present in the guest. This is a development release for QEMU Q35/OVMF,
with shared kernel privilege and no persistent filesystem or desktop.

Implemented: native ELF loader; memory-map allocator; GDT/TSS/IDT and diagnostic
exceptions; PIT timer; COM1 serial; PS/2 keyboard; GOP framebuffer text; Python RAM
VFS; cooperative scheduler; PyInit; PyShell; 24 utilities; Python applications,
source imports from RAM and a MicroPython REPL. No fabricated initialization or
memory statistics are used. See [limitations](docs/known-limitations.md).

## Build and run

Use a checkout **inside the WSL Linux filesystem**. The development checkout for
this session is `/home/wsl/PyOS` in Debian. `E:\Code\PyOS` is a source/artifact
mirror. Run these commands from PowerShell:

```powershell
wsl -d Debian --cd /home/wsl/PyOS -- make build
wsl -d Debian --cd /home/wsl/PyOS -- make image
wsl -d Debian --cd /home/wsl/PyOS -- make run-serial
```

In a fresh Linux checkout:

```sh
git submodule update --init runtime/micropython
make deps       # Debian/Ubuntu packages; requires sudo only for installation
make configure
make -j4 image  # builds both GPT image and UEFI ISO
make run        # graphical QEMU, if the host has a working graphical display
make run-serial # headless, interactive serial terminal
```

Requirements: GCC/binutils, Make, Python 3, Git, GNU-EFI, QEMU x86-64, OVMF,
xorriso, dosfstools, mtools and gdisk. Clang, NASM and GDB are also checked/installed
for development; the current assembly uses GNU as through GCC. KVM is used when
accessible; `ACCEL=tcg make run-serial` selects emulation. Normal builds and VM
runs need no root. Storage arguments name generated image files only.

`make help` lists all targets. `make iso` also generates both image formats.
`python3 tools/run.py --serial --iso` boots the ISO. Exit QEMU serial sessions
with Ctrl-A X, or use `shutdown` in the guest. `reboot` resets Q35; launchers use
`-no-reboot`, so the QEMU process exits on reset. RAM files disappear on reboot.

## Test

```sh
make test
make test-boot
python3 tests/boot/test_boot.py --all
make audit
```

Host tests cover portable policies. Native tests compile the actual physical
allocator and framebuffer bounds implementation. Boot tests interact with the
real guest via serial and inject PS/2 events through QMP. The expanded suite also
tests TCG, platform reset and five native CPU faults. Logs and framebuffer captures
are retained in `build/`. See [testing](docs/testing.md) and the generated
[implementation report](docs/implementation-report.md) for executed results.

## Guest examples

```text
version
free
mkdir /tmp/example
python -c "from pyos import filesystem as f; f.write('/tmp/example/note', 'hello')"
cat /tmp/example/note
python /home/user/hello.py
python
```

The REPL accepts expressions and statements; Ctrl-D returns to PyShell. Floating
point and CPython's standard library are not enabled. All applications share the
interpreter and kernel privilege; this is not a security boundary.

## Repository

`boot/uefi`: loader; `hal`: machine code and ABI; `runtime/ports/pyos`: dedicated
bare-metal port; `runtime/micropython`: pinned upstream submodule; `kernel`:
Python services; `drivers`: Python rendering/input policy; `userspace`: PyInit,
PyShell and PyCoreutils; `libraries/pyos`: application API; `tests`: host/native/VM
checks; `tools` and `scripts`: build/test tools; `docs`: architecture and limitations;
`build` and `dist`: ignored generated output. Future desktop, package and storage
directories are intentionally not populated with placeholders.

First-party license: [MIT](LICENSE). See [upstream notices](THIRD_PARTY_NOTICES.md).
