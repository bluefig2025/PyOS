# PyOS 0.1.0 — implementation and validation report

Validated development target: x86-64 QEMU Q35/OVMF, one active CPU, 512 MiB RAM. The guest runs independently after ExitBootServices, with its own CR3, descriptor tables, IRQ handlers and embedded MicroPython. No Linux runtime is used in the guest.

The initial development-release acceptance scope passed: native boot, bare-metal Python, serial/framebuffer consoles, PS/2 input, hardware timing, RAM files, cooperative tasks, PyInit/PyShell, utility operations and application execution. This is a development OS with explicit limitations, not a general-purpose production release.

## Source and environment

Canonical WSL repository: `/home/wsl/PyOS`; Windows mirror: `E:\Code\PyOS`. A fresh checkout at `/home/wsl/PyOS-clean-validation` was built and tested independently. The final artifacts below are copied from that clean-checkout validation.

Validated source commit: `ab944f60604be5438a45e3407220deaa79b430f8`. Documentation/report-only changes can follow this commit.

MicroPython: `ecfdd5d6f9be971852003c2049600dc7b3e2a838` (v1.24.1 commit, pinned Git submodule, unmodified).

Platform: `Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.41`. CPU threads: 16. KVM access: True. RAM: MemTotal:       12210036 kB. Free Linux storage at report time: 954952982528 bytes.

```text
binutils	2.44-3
clang	1:19.0-63
dosfstools	4.2-1.2
gcc	4:14.2.0-1
gdb	16.3-1
git	1:2.47.3-0+deb13u1
gnu-efi	3.0.18-1+deb13u1
make	4.4.1-2
mtools	4.0.48-1
nasm	2.16.03-1
ovmf	2025.02-8+deb13u1
python3	3.13.5-1
qemu-system-x86	1:10.0.13+ds-0+deb13u1
xorriso	1.5.6-1.2+b1
```

Missing development tools were installed inside Debian through its package manager. No Windows boot/WSL/virtualization settings or physical storage devices were changed. Normal compilation and QEMU tests ran as user wsl. Firmware variables were copied for each VM.

## Actual repository structure

```text
.gitignore
.gitmodules
LICENSE
Makefile
README.md
THIRD_PARTY_NOTICES.md
VERSION
boot/uefi/main.c
docs/application-api.md
docs/application-porting.md
docs/architecture.md
docs/boot-process.md
docs/build-guide.md
docs/filesystem.md
docs/hardware-abstraction.md
docs/interrupt-model.md
docs/known-limitations.md
docs/memory-management.md
docs/release-notes.md
docs/roadmap.md
docs/runtime-port.md
docs/shell.md
docs/testing.md
drivers/__init__.py
drivers/font.py
drivers/framebuffer.py
drivers/keyboard.py
hal/include/boot.h
hal/include/hal.h
hal/include/memory.h
hal/x86_64/interrupts/entry.S
hal/x86_64/kernel.ld
hal/x86_64/memory/physical.c
hal/x86_64/platform/hal.c
kernel/__init__.py
kernel/boot.py
kernel/console.py
kernel/logging.py
kernel/main.py
kernel/memory.py
kernel/scheduler.py
kernel/system.py
kernel/vfs.py
libraries/pyos/__init__.py
libraries/pyos/console.py
libraries/pyos/filesystem.py
libraries/pyos/system.py
licenses/FONT8X8-NOTICE.txt
runtime/ports/pyos/Makefile
runtime/ports/pyos/main.c
runtime/ports/pyos/manifest.py
runtime/ports/pyos/module.c
runtime/ports/pyos/mpconfigport.h
runtime/ports/pyos/mphalport.h
runtime/ports/pyos/qstrdefsport.h
scripts/deps.sh
scripts/sync-to-wsl.ps1
tests/boot/test_boot.py
tests/integration/test_debug.py
tests/native.c
tests/unit/test_services.py
tools/audit.py
tools/configure.py
tools/environment.py
tools/image.py
tools/import-font.py
tools/ppm-to-png.py
tools/report.py
tools/run.py
userspace/__init__.py
userspace/pycoreutils/__init__.py
userspace/pyinit/__init__.py
userspace/pyshell/__init__.py
runtime/micropython/  [pinned upstream submodule]
build/  [ignored generated output and test evidence]
dist/  [ignored release artifacts and licenses]
```

## Native versus Python composition

Physical line counts include blanks/comments; byte counts avoid formatting bias. Tests are included in first-party categories. Vendor code is never counted as first-party Python. Generated source and font data are separate, and binary artifacts are excluded.

| Category | Files | Lines | Bytes |
|---|---:|---:|---:|
| Build and tooling scripts | 13 | 543 | 29589 |
| First-party Assembly | 1 | 109 | 1326 |
| First-party C (including headers) | 12 | 911 | 31531 |
| First-party Python | 24 | 1375 | 47894 |
| Generated source | 36 | 19076 | 531133 |
| Third-party MicroPython source | 3733 | 595155 | 22435025 |
| Third-party embedded font (public domain) | 1 | 2 | 3308 |

Python owns kernel/service policy, VFS, scheduler, logging, input translation, rendering layout, shell, utilities and application APIs. Native C/Assembly supplies pre-interpreter firmware/memory setup, CPU/IRQ instructions, GC integration, port access and bounded bulk pixels. The upstream runtime is a separately reported C dependency. The native-policy audit identifies PS/2 initialization policy and graphics buffering as future candidates for higher-level Python APIs; interrupt entry and CR3 operations must remain native.

## Implemented and unsupported features

Implemented: separate UEFI ELF bootstrap, removable-media path, memory map and ExitBootServices retries, private stack/GC heap, physical page accounting, identity mappings, GDT/TSS/IDT, five diagnosed CPU faults, PIC/PIT IRQs, PS/2 event queue, COM1, RGB/BGR GOP text/font/scrolling/colors, Python RAM VFS and source-import/open integration, cooperative task lifecycle/events, bounded five-level logging, PyInit, PyShell quoting/variables/history/editing/status, all 24 required utilities, application and REPL execution.

Unsupported: persistence/block devices, APIC/SMP, preemptive or isolated processes, ring 3/syscalls/security boundaries, USB, networking, graphical desktop, packages, CPython extension/stdlib compatibility, floats, general ACPI power discovery and physical hardware support. Physical pages cannot be freed; mappings are broad supervisor RWX below 4 GiB. See [known limitations](known-limitations.md) for complete boundaries and known editor/serial-output issues.

## Commands executed and actual results

```sh
make clean
make -j4 image iso
make test
python3 tests/boot/test_boot.py --all
# Fresh Git clone and pinned submodule initialization, then:
make -j4 image
make test
python3 tests/boot/test_boot.py --all
python3 tests/integration/test_debug.py
sgdisk --verify dist/PyOS-0.1.0-x86_64.img
xorriso -indev dist/PyOS-0.1.0-x86_64.iso -report_el_torito plain
(cd dist && sha256sum -c SHA256SUMS)
```

16 host Python tests passed; the native executable suite passed. 318 guest checks passed across eight VM boots: full IMG and ISO command tests, a TCG boot/reset and five native fault boots.

A separate GDB integration boot passed: hardware breakpoint reached kernel_entry with DWARF source and RIP inspection. An initial software-breakpoint attempt timed out because loading the ELF overwrote it; the hardware breakpoint resolved this.

```text
BOOT img-auto reached PyShell
PASS img-auto 121 checks; serial, PS/2, framebuffer, poweroff
BOOT iso-auto reached PyShell
PASS iso-auto 121 checks; serial, PS/2, framebuffer, poweroff
BOOT img-tcg reached PyShell
PASS TCG boot, Python application, platform reset
BOOT fault-divide reached PyShell
PASS native divide exception diagnostics
BOOT fault-opcode reached PyShell
PASS native opcode exception diagnostics
BOOT fault-protection reached PyShell
PASS native protection exception diagnostics
BOOT fault-page reached PyShell
PASS native page exception diagnostics
BOOT fault-double reached PyShell
PASS native double exception diagnostics
ALL BOOT TESTS PASSED: 318 checks
```

Behavioral checks include actual RAM content, source imports, exact 4096-byte allocator decrement, GC retention/exhaustion, recovery from errors, REPL output 4 and PYOS_RUNTIME_TEST, live scheduler completion/run counts/event cancellation, PS/2 modifiers/history, nonblank framebuffer capture/scrolling, Q35 poweroff and reset. Both binary media were booted, not merely inspected. Framebuffer PNG was also visually inspected during development.

Resolved failures: EFI conversion omitted .rodata; OVMF occupied the first 16 MiB load address; port stdout signature and MPZ digit width mismatches; inverted VFS stat enum values; shell quoting discarded Python backslashes; Shift-release byte was mistaken for a keyboard startup acknowledgment. Fixes were rebuilt and retested. Initial float-division testing was corrected to integer division because floats are explicitly disabled.

## Boot log excerpt

```text
PyOS UEFI bootstrap
Boot services terminated
PyKernel native entry
Physical memory initialized; own CR3, GDT, IDT; PIT and PS/2 enabled
MicroPython initialized
[10] INFO Python kernel started: PyOS 0.1.0
[20] INFO Framebuffer console initialized
[20] INFO CPU vendor: AuthenticAMD
[20] DEBUG Build profile: development; runtime heap bytes: 16777216
[30] INFO Hardware timer ticks advance
[30] INFO RAM filesystem initialized
[30] INFO PyInit started
[30] INFO PyShell ready
Welcome to PyOS 0.1.0
pyos:/$
```

## Release artifacts

Artifacts exist in both `/home/wsl/PyOS/dist` and `E:\Code\PyOS\dist`. ISO is a genuine El Torito UEFI image; raw disk is GPT with a FAT32 ESP. ELF retains debug symbols. Source dependency/build reproduction is pinned; byte-for-byte reproducibility across host compiler/package versions or FAT/GPT creation timestamps/identifiers is not claimed.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| PyOS-0.1.0-x86_64.iso | 71559168 | `f9bb35d6a1638391534acf86a4db1042b127537e09caac212bb1628e25d44fd0` |
| PyOS-0.1.0-x86_64.img | 83886080 | `66b51eb80628c5b5990e6465b2230ea63d36c85eaaa562f5d7e311483ccac8c6` |
| PyOS-0.1.0-x86_64.elf | 3931656 | `f625b19cb9a805c7ca0708dd06bd4a90692920e1bb4fcfd38c312e8c8a2da39e` |

Additional files: SHA256SUMS, BUILD-INFO.txt, RELEASE-NOTES.md, LICENSE, THIRD_PARTY_NOTICES.md and full upstream notices under licenses/.

## Exact launch and verification commands

```powershell
wsl -d Debian --cd /home/wsl/PyOS -- make run-serial
wsl -d Debian --cd /home/wsl/PyOS -- python3 tools/run.py --serial --iso
wsl -d Debian --cd /home/wsl/PyOS -- make run-serial ACCEL=tcg
wsl -d Debian --cd /home/wsl/PyOS -- make debug
```

```sh
cd /home/wsl/PyOS/dist && sha256sum -c SHA256SUMS
```

Interactive launch rebuilds images by design. To launch the exact already-validated artifacts without rebuilding, use `python3 tools/run.py --serial` (or add `--iso`) from `/home/wsl/PyOS`.

## Remaining work

No unresolved failure blocked the documented initial Q35 development target. Known limitations remain substantive: no security/process isolation, no persistent storage, monotonic physical allocation, broad RWX mapping, basic line-editor visual cursor and serial-only native tracebacks/imported-module print. They are not represented as implemented features. Recommended next milestone: PyOS 0.2.0 memory ownership/reclamation and guarded mappings, then PCI enumeration and safer APIs. The later desktop/network/package roadmap remains unimplemented.
