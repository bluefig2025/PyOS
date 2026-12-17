# PyOS 26.0 CPython validation

The December 17 development build came from a clean clone of Windows source
`9548181`. The build used the cached SHA-256 pinned CPython 3.13.5 and musl
1.2.5 toolchain. The supervisor contains 587 frozen module entries and the
isolated runtime contains 546, including first-party modules. Some modules
still require unsupported OS services. See the [port guide](runtime-port.md).

## Guest results

| Test | Observed result |
|---|---|
| Host and native | 46 Python tests passed. Native tests covered the ABI, memory allocator, reserved ranges and framebuffer bounds. GDB stopped at `kernel_entry`. |
| UEFI boot and recovery | 616 checks passed, including disk and ISO boots, interpreter identity, imports from the guest filesystem, `python -m`, arithmetic, SHA-256, date and sleep, exceptions and restart eligibility. |
| Desktop | 119 interaction checks and 52 workspace checks passed. Tested all five resolutions from 800×600 through 1920×1080 and software emulation at 1024×768. |
| Processes | KVM and TCG runs filled the 32 slots, contained faults, exercised preemption, grew an 8 MiB byte array, rejected a 64 MiB request and reclaimed memory. |
| Multiprocessing | User tasks ran on all requested CPUs with masks `0x1`, `0xf` and `0xff` for 1, 4 and 8 CPUs. Four-CPU TCG also reached `0xf`. |
| Storage | VirtIO, AHCI, full-volume recovery, low memory and persistence across two boots passed on disposable disks. |
| Stress | A 60-second idle interval added one frame with zero dropped input events or recorded errors. Physical allocations before and after stress were both 21,241,856 bytes. |
| Windows | The extracted ZIP passed checksums. Native Windows QEMU TCG booted a four-CPU graphical VM, displayed CPython results, restarted via F5 without a second firmware boot and halted on Esc. The batch launcher also ran a two-CPU text-mode CPython command and shut down. |

![CPython in PyTerminal on Windows QEMU](screenshots/desktop-cpython.png)

Tests targeted QEMU Q35 with UEFI. Physical hardware and WHPX were not tested.
The ISO embeds a 64 MiB EFI boot image. xorriso records zero in the 16-bit
El Torito size field for this large image. OVMF booted it successfully.

## Repeating the checks

Build with `make image`, then run `CPUS=4 BOOT_TIMEOUT=90 IDLE_SECONDS=60 python3 tools/report.py`
and `python3 tools/package_windows.py`. The recorded run used these same test
programs in independent groups. Windows QEMU verification is separate. In
PyTerminal, enter `python` followed by `import sys, math`, then
`sys.implementation.name, sys.platform, math.pi`. Expect
`('cpython', 'pyos', 3.141592653589793)`. Press Ctrl+D to return.
