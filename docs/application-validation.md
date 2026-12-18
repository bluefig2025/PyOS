# PyOS 26.0 application runtime validation

The December 18, 2026 build came from a clean checkout of Windows commit
`a351742`. The tests used QEMU Q35 and UEFI. The full disk and ISO include
a 1,118-file application archive. See the [application guide](application-runtime.md)
for commands and compatibility limits.

![Qt on Windows after keyboard input](screenshots/desktop-qt-windows.png)

## Application checks

- The guest loaded `libm.so.6` through ctypes, reported PyOS through uname,
  imported OpenSSL 3.5.10 and evaluated expressions at the `python3` prompt.
- Five workers slept and joined with five distinct native IDs. A separate
  run synchronized the main thread and 31 workers with a barrier. Eight
  ThreadPoolExecutor workers processed 1,000 integers with a sum of 499,500.
  After ten additional QtCore imports in fresh processes, physical allocations
  returned to the initial 21,241,856 bytes.
- With no NIC, pip installed `packaging==25.0` from the bundled wheel onto
  a disposable FAT32 volume. A new VM imported version 25.0 from that volume.
- The guest fetched a page from a loopback test server via the QEMU gateway.
  Separately, the ISO resolved `pypi.org` and received HTTP 200 using verified
  HTTPS. pip downloaded the wheel from PyPI and a fresh process imported it.
- The desktop displayed a Qt 6.8.2 window. QEMU keyboard and mouse events
  changed the digest to the expected SHA-256 of `Hello from PyOSabcd`.
  A separate QPushButton script from `/home/user/demo.py` produced a frame
  and supplied its own window title.
- Windows QEMU TCG booted the extracted ZIP with four CPUs. The launcher
  search opened Fingerprint. Typing `abcd` and pressing Enter updated the
  digest. The Windows batch launcher with `--network --no-data --serial`
  ran dynamic CPython, installed from PyPI, imported the package and shut down.
- A separate `APPS=0` image booted with 512 MiB, ran the static interpreter
  and reported that the optional application archive was absent.

## Regression checks

All 14 test groups passed. The original boot test assumed at most 1 GiB RAM.
The rerun checked against QEMU's reported base memory, accommodating the
1536 MiB default. This adjustment changed the test alone.

| Area | Results |
|---|---|
| Build and boot | Source audit, 46 host Python tests, native checks, GDB breakpoint at kernel entry and 616 boot checks passed, including faults and warm recovery. |
| Desktop | 119 interaction checks and 52 workspace checks passed. Five resolutions and software emulation worked. |
| Processes | KVM and TCG isolation, scheduling, full-table recovery and heap exhaustion tests passed. Static tasks used up to eight CPUs. |
| Storage | VirtIO, AHCI, low memory, full media and two-boot persistence passed with temporary data images. |
| Stress | One additional frame in 60 seconds idle. Zero dropped events or reported errors. Native allocations returned to baseline. |

Repeat the automated groups using `make image` and
`CPUS=4 BOOT_TIMEOUT=150 IDLE_SECONDS=60 python3 tools/report.py`.
Build the Windows ZIP with `python3 tools/package_windows.py`. The live
PyPI, native Windows and extra thread-load checks were separate. The ISO
uses a 224 MiB EFI image. xorriso warns that the size exceeds the El Torito
16-bit field and records zero. OVMF successfully booted it.
WHPX and physical machines were not tested.
