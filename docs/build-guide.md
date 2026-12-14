# Build guide

Build from a Linux Git checkout. The reference toolchain uses Debian 13,
GCC 14, GNU Make, GNU-EFI, QEMU and OVMF 4 MiB firmware. The [Windows launcher](../Launch-PyOS.bat)
runs prebuilt images directly on Windows.

Run these commands from the repository root on Linux.

```sh
git submodule update --init runtime/micropython
make deps  # optional package installation only
make configure
make build
make image
make test test-input test-graphics
make test-boot
python3 tests/boot/test_boot.py --all
```

`configure` verifies the exact MicroPython commit and stages frozen modules. It
does not fetch dependencies. The upstream `mpy-cross` is built as a host compiler
and is never used as the guest runtime. The port and kernel build freestanding,
without host libc, Linux syscalls, PIE, red zone or SIMD register assumptions.
Development builds retain DWARF symbols. Runtime modules are frozen bytecode.

Targets: `help`, `deps`, `configure`, `build`, `image`, `iso`, `run`, `run-serial`,
`debug`, `test`, `test-boot`, `audit`, `clean`, `distclean`. `clean` removes only
generated build trees; `distclean` also removes release files, retaining upstream
source and its compiled host mpy-cross. Remove the upstream mpy-cross build with
`make -C runtime/micropython/mpy-cross clean` when validating a completely fresh build.

Options: `CC=gcc` or `CC=clang` selects the compiler; GCC is the tested toolchain.
`JOBS=8` limits parallel compilation. `QEMU`, `OVMF_CODE`, `OVMF_VARS`, `MEMORY`,
`CPUS` and `ACCEL=auto|kvm|tcg` configure the VM. The kernel initializes one CPU;
extra configured vCPUs are not brought online. Defaults: Q35, 512M, one CPU,
KVM if accessible, otherwise TCG. `BUILD_TYPE=development|debug|release` selects
size optimization, no optimization, or speed optimization respectively.
`DEBUG_LOGGING=0` suppresses DEBUG entries. Only the default development profile
has full release validation. Debug symbols are always retained. Changing the
profile invalidates object dependencies.
`make debug` starts QEMU paused with a GDB stub on localhost port 1234:

```sh
gdb dist/PyOS-0.2.0-x86_64.elf
# target remote :1234
# hbreak kernel_entry
# continue
```

Use a hardware breakpoint before loading: the ELF copy would overwrite an early
software breakpoint. The integration test `python3 tests/integration/test_debug.py`
checks that GDB resumes UEFI and stops at the native kernel entry.

Every run makes a temporary writable copy of OVMF variables; the system firmware
files are read-only. The ISO contains a real FAT EFI boot image with an El Torito
entry. The raw image is GPT, with a 64 MiB FAT32 ESP starting at sector 2048.
Neither image-generation script takes a physical device argument.

## Desktop builds

Use `make desktop` for both media, `make run-desktop` to build and open the
graphical disk, or `python3 tools/run.py --iso` for the existing ISO.
`python3 tools/run.py --text` boots the text console in a window and
`python3 tools/run.py --serial` starts headless text. The five accepted
`--resolution` values are 800x600, 1024x768, 1280x720, 1280x800 and 1920x1080.
Selection happens before EFI boot services terminate.

The build stages desktop code and the checked-in glyph atlas automatically.
The pinned MicroPython revision is checked by configure. The Debian tool versions
used for these binaries are in `dist/BUILD-INFO.txt`. Build from the Linux Git
checkout with its submodule initialized. Use `make release` for the
[full suite](desktop-testing.md). It rewrites current build metadata, evidence
and image hashes. Keep historical release files separately before using distclean.

## Windows release package

The Windows launcher reads `VERSION` next to the batch file and looks for
`dist/PyOS-<version>-x86_64.img`. It uses QEMU's bundled UEFI files with a
separate writable copy of the firmware variables for each run. QEMU is installed
separately and is excluded from the ZIP.

After `make image`, run `python3 tools/package_windows.py` on Linux or
`python tools/package_windows.py` on Windows. The packager checks the disk
against `dist/SHA256SUMS` and includes the launcher, disk, notices, version
and quick start instructions. Upload the resulting ZIP and its SHA-256 sidecar
as GitHub Release assets if publishing a release. Keep `dist/` out of Git.

To verify a downloaded package in PowerShell, compare the output of
`Get-FileHash .\PyOS-0.2.0-Windows-x86_64.zip` with the published SHA-256 value.
Extract the archive before opening `Launch-PyOS.bat`.
