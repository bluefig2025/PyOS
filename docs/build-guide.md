# Build guide

Test environment: Windows host, Debian 13.6 WSL2, Linux 6.18.58.1, GCC 14.2.0,
GNU Make, GNU-EFI 3.0.18, QEMU 10.0.13 and OVMF 4 MiB firmware. The host reported
16 CPU threads, approximately 11 GiB RAM and 891 GiB free in the Linux filesystem.
`/dev/kvm` is accessible to user `wsl`. NASM, Clang and GDB were initially missing
and installed. All guest storage used regular files. No Windows boot, WSL or
virtualization settings were changed.

Clone into the Linux filesystem and run the following commands.

```sh
make deps  # optional package installation only
make configure
make build
make image
make test test-input test-graphics test-storage
make test-boot
make test-apps
python3 tests/boot/test_boot.py --all
```

The first build downloads SHA-256 pinned CPython 3.13.5 and musl 1.2.5
source archives. Keep the cache in a Linux directory without spaces. Its
default location is `~/.cache/pyos/3.13.5-musl-1.2.5`. Use a fresh directory
with `make PYOS_TOOLCHAIN="$HOME/.cache/pyos/rebuild" image` to build both
from scratch. Full images also use Debian 13 amd64 packages and a wheel cached under `build/apps`. Run `make image APPS=0` for the smaller static runtime. The kernel also needs the pinned lwIP archive. See [application builds and tests](application-runtime.md). See the
[runtime port](runtime-port.md) for guest capabilities.

`make clean` removes the local build directory and retains the toolchain.
`make distclean` also removes release files. Archive any older images first.
Run `make help` for the target list. GCC is required for the runtime.
`JOBS=8` limits parallel compilation. `QEMU`, `OVMF_CODE`, `OVMF_VARS`, `MEMORY`,
`CPUS` and `ACCEL=auto|kvm|tcg` configure the VM. The kernel brings up to eight xAPIC CPUs online.
Run `CPUS=4 make run` or `Launch-PyOS.bat --cpus 4`. The defaults are Q35, 1536M, two CPUs,
KVM if accessible, otherwise TCG. `BUILD_TYPE=development|debug|release` sets
the reported build profile. The runtime uses size optimization.
`DEBUG_LOGGING=0` suppresses DEBUG entries. The kernel ELF in `dist` retains
the symbol table. Use `build/cp/kernel.elf` for available debug information.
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

The build links the isolated user CPython image from `runtime/cpython`
into the supervisor ELF. The build stages desktop code, glyphs and icons
automatically. `dist/BUILD-INFO.txt` records the runtime and build packages.
Use `make release` for the [full suite](desktop-testing.md).
It rewrites current build metadata, evidence and image hashes. Keep historical
release files separately before using distclean.

## Windows release package

`make release` compiles the system, creates both boot media, runs the full suite and packages Windows. `python3 tools/package_windows.py` repackages an existing verified build. It checks the system and data images against `dist/SHA256SUMS` and includes the batch launcher, template, boot disk, version file, notices and build information. The ZIP has a separate `.zip.sha256` file. QEMU and its firmware are installed separately.

Extract the full ZIP before launching. See [Windows options and persistent storage](persistent-storage-guide.md). Images and the ZIP belong in release assets. Git ignores `build`, `dist` and `data`. Use a Git checkout for revision metadata.

`make data-disk` creates a fresh `data/home.img` and refuses overwrites. Use `make test-storage`, `make test-storage-guest` and `make test-persistence` for targeted checks. See [test procedures](storage-testing.md).
