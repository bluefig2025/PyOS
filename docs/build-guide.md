# Build guide

Test environment: Windows host, Debian 13.6 WSL2, Linux 6.18.58.1, GCC 14.2.0,
GNU Make, GNU-EFI 3.0.18, QEMU 10.0.13 and OVMF 4 MiB firmware. The host reported
16 CPU threads, approximately 11 GiB RAM and 891 GiB free in the Linux filesystem.
`/dev/kvm` is accessible to user `wsl`. NASM, Clang and GDB were initially missing
and installed. All guest storage used regular files. No Windows boot, WSL or
virtualization settings were changed.

Clone into the Linux filesystem, initialize the pinned submodule, then run:

```sh
git submodule update --init runtime/micropython
make deps  # optional package installation only
make configure
make build
make image
make test test-input test-graphics test-storage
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
`CPUS` and `ACCEL=auto|kvm|tcg` configure the VM. The kernel brings up to eight xAPIC CPUs online.
Run `CPUS=4 make run` or `Launch-PyOS.bat --cpus 4`. The defaults are Q35, 512M, two CPUs,
KVM if accessible, otherwise TCG. `BUILD_TYPE=development|debug|release` selects
size optimization, no optimization, or speed optimization respectively.
`DEBUG_LOGGING=0` suppresses DEBUG entries. Only the default development profile
has full release validation. Debug symbols are always retained. Changing the
profile invalidates object dependencies.
`make debug` starts QEMU paused with a GDB stub on localhost port 1234:

```sh
gdb dist/PyOS-26.0-x86_64.elf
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

`scripts/sync-to-wsl.ps1` updates the session's Linux checkout from the Windows
mirror; it excludes Git metadata, upstream source and generated output. It is
session-specific and is not required for a normal Linux checkout.

## Desktop builds

Use `make desktop` for both media, `make run-desktop` to build and open the
graphical disk, or `python3 tools/run.py --iso` for the existing ISO.
`python3 tools/run.py --text` boots the text console in a window and
`python3 tools/run.py --serial` starts headless text. The five accepted
`--resolution` values are 800x600, 1024x768, 1280x720, 1280x800 and 1920x1080.
The Windows launcher accepts the same choices after `--resolution`. Selection happens before EFI boot services terminate.

The build first compiles the isolated user-mode MicroPython image under `runtime/ports/process`, then embeds it in the supervisor ELF. The build stages desktop code and the checked-in glyph and icon atlases automatically.
The pinned MicroPython revision is checked by configure. The Debian tool versions
used for these binaries are in `dist/BUILD-INFO.txt`. Build from the Linux Git
checkout with its submodule initialized. The Windows checkout has its own Git history and the same upstream pin. Use `make release` for the [full suite](desktop-testing.md).
It rewrites current build metadata, evidence and image hashes. Keep historical
release files separately before using distclean.

## Windows release package

`make release` compiles the system, creates both boot media, runs the full suite and packages Windows. `python3 tools/package_windows.py` repackages an existing verified build. It checks the system and data images against `dist/SHA256SUMS` and includes the batch launcher, template, boot disk, version file, notices and build information. The ZIP has a separate `.zip.sha256` file. QEMU and its firmware are installed separately.

Extract the full ZIP before launching. See [Windows options and persistent storage](persistent-storage-guide.md). Images and the ZIP belong in release assets. Git ignores `build`, `dist` and `data`. A GitHub source archive does not supply the MicroPython checkout. Clone with submodules for development.

`make data-disk` creates a fresh `data/home.img` and refuses overwrites. Use `make test-storage`, `make test-storage-guest` and `make test-persistence` for targeted checks. See [test procedures](storage-testing.md).
