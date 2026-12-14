# PyOS 0.3.0 · Hardware and Unix Foundation

**Target** — Independent x86-64 UEFI operating system on QEMU Q35 with one CPU. A bare-metal MicroPython runtime hosts PyKernel, the hardware drivers, PyFS and the desktop. Linux and Windows run the development tools and QEMU only.

![A script executed after shutdown and restart](screenshots/desktop-persistence-boot2.png)

## Provenance

Development began on 14 December 2026 at 15:11:15 US Central. Implementation, testing and packaging took approximately 38 minutes of elapsed time. The canonical branch is `main` in `/home/wsl/PyOS`, with a separate Windows history in `E:\Code\PyOS`. The build began from a clean clone and checked out upstream MicroPython `ecfdd5d6f9be971852003c2049600dc7b3e2a838`. The original validated 0.2.0 files and reports are retained.

| Canonical revision | Change |
|---|---|
| `82b66a4` | Baseline at pyos-0.2.0 |
| `9b60be3` | Native hardware bridge, registry, ACPI, PCI and interrupts |
| `dabce57` | Actual VirtIO and AHCI DMA operations |
| `877a163` | Partitioning, FAT32 and mount routing |
| `c918544` | Device views, descriptors, shell, desktop integration and guest tests |
| `246c321` | AHCI MSI, ownership, block cache, test suites and launchers |
| `57b659d` | Mapped spans, caller buffers and device identifiers |
| `4dbb525a216a910b03702635759a4957491b5736` | Exact clean source used to build the distributed binaries |
| `git rev-parse pyos-0.3.0` | Final documentation and refreshed guest evidence, resolved separately in each repository |

The validated revision changed 124 files relative to the WSL baseline. The Windows branch started at `18478a3`. Its original root license, historical reports, Git history and pinned submodule remain local to that repository. Release assets and logs are ignored by Git. No remote publishing or host boot and virtualization changes were performed.

## What runs in the guest

- **PyDriver** registers platform, PCI and block buses. Registry binding owns exclusive or explicitly shared resources. A failed probe stops the instance before releasing claims or quarantines the resources on stop failure. Startup continues with RAM storage when no suitable disk mounts.
- **PyACPI and PyPCI** validated the XSDT, MADT, MCFG, FADT and HPET. The tested Q35 reported APIC ID 0, local APIC `0xfee00000`, IOAPIC `0xfec00000` and segment-zero ECAM `0xe0000000` for buses 0–255. PCI configuration uses ECAM with a mechanism 1 fallback. No destructive BAR resizing is performed.
- **Observed PCI hardware** included Intel `8086:29c0` host bridge, `8086:2918` LPC, `8086:2922` AHCI, `8086:2930` SMBus, VGA `1234:1111`, VirtIO `1af4:1001` and `1af4:1042`. A `1b36:000c` PCIe root port led to `01:00.0`. QMP identities were compared to guest output. Enumeration does not imply a bound driver. Display uses GOP. The platform adapters cover PIT, UART and PS/2.
- **Interrupts and DMA** start on the PIC, switch supported ISA routes through the IOAPIC with MADT overrides, and use optional MSI for AHCI. Native entry counts events, queues input and issues EOI. Python runs at cooperative safe points. A 2 MiB contiguous reserved arena supplies page-aligned buffers below 4 GiB. Identity mapping and coherent x86 DMA permit bus addressing with explicit publication and completion fences.
- **Storage** uses real PCI capabilities and one split virtqueue per VirtIO disk. Status, used index, head and length are checked. AHCI uses ATA IDENTIFY, LBA48 DMA EXT commands, one command slot and one PRDT entry per port, optional MSI and checked polled completion. Both paths flush through PyBlock. Each physical disk has a bounded write-through cache. Partition devices enforce their own bounds.
- **PyFS** routes RAM, provider and FAT32 mounts. The parser supports primary MBR and mirrored GPT with CRC checks. FAT32 uses checked chains, allocation tracking, short and ASCII long names, mirrored updates, replacement data in free space, staged metadata and best-effort rollback. PyInit mounts a marked data disk at `/home`. Shutdown blocks changes, synchronizes volumes, flushes devices and stops queues before the Q35 power transition.
- **Unix interfaces** include session descriptors 0–63, byte reads and writes, seek, append, duplication, close and ioctl. DevFS exposes endpoints, SysFS the hardware tree, ProcFS live kernel state. PyShell supports quoting, environment expansion, exit status, PATH scripts, wildcards, redirection and sequential text pipelines. Added commands include `lspci lsblk lsmod mount umount df du sync stat find grep head tail wc hexdump blkid fdisk -l`. `modprobe` reports that runtime loading is unavailable.
- **PyDesktop** adds PyDisk for inspection and explicit read-only mounts. PyFiles uses the same volume tree, PyEdit retains open documents, PySettings indicates persistent or volatile configuration and PyTop shows actual DMA, cache, transfer and IRQ counters. See [metric definitions](procfs.md).

![PyDisk showing a FAT32 GPT partition and free space](screenshots/desktop-disk.png)

## Source audit

`python3 tools/audit.py` counts physical lines, including comments and blank lines. Of 7,750 first-party runtime lines, 6,258 are Python (80.75%), 1,370 C including headers (17.68%) and 122 assembly (1.57%). Upstream, generated data, tests and tools are separate. The subsystem breakdown counts the individual Python implementations. Shared native primitives are counted once in the C and assembly totals.

Source | Files | Physical lines | Bytes
---|---:|---:|---:
Build and launch tools | 17 | 1006 | 40284
First-party Assembly | 1 | 122 | 1480
First-party C (including headers) | 13 | 1370 | 48111
First-party Python | 55 | 6258 | 207805
Generated C and headers | 15 | 87823 | 2971985
Generated font resources | 2 | 391 | 171046
Tests (including native tests) | 15 | 1924 | 74222
Third-party MicroPython source | 3733 | 595155 | 22435025

Python subsets | Files | Physical lines | Bytes
---|---:|---:|---:
AHCI | 1 | 172 | 5764
DMA | 1 | 40 | 1367
DevFS | 1 | 88 | 2993
FAT32 | 1 | 490 | 16640
File descriptors | 1 | 118 | 3862
Graphical applications | 7 | 877 | 30952
Partition parsing | 1 | 107 | 3738
ProcFS | 1 | 46 | 1667
PyACPI | 1 | 187 | 6694
PyBlock | 1 | 141 | 5152
PyCompositor | 1 | 191 | 7412
PyDesktop | 3 | 603 | 21441
PyDriver | 1 | 104 | 3301
PyGUI | 2 | 599 | 19866
PyGraphics | 1 | 166 | 4880
PyInput | 2 | 178 | 5789
PyPCI | 1 | 147 | 4679
SysFS | 1 | 101 | 3199
VFS | 1 | 405 | 11626
VirtIO Block | 1 | 60 | 2091
VirtIO transport | 1 | 147 | 5078

The loader and boot ABI gained the RSDP field. Native additions include bounded firmware and descriptor copies, typed port and volatile MMIO operations, page-table updates with TLB invalidation, mapped-address translation, DMA arena copies and fences, framebuffer reads, APIC switching, interrupt counters, EOI handling and assembly stubs. The port enables bytearray slice assignment for binary records. Native code performs operations requiring CPU instructions, stable physical memory or work before Python is safe. Python handles parsing, driver policy, queue and command structures, filesystem algorithms and utilities. See [attribution and specification references](../THIRD_PARTY_NOTICES.md).

## Reproduction

Before changes, the original checksums, 27 Python tests, native tests, 318 guest checks, GDB, six graphics configurations, 119 desktop checks and stress run passed. Baseline logs remain in `build/baseline03`. The final run used Debian WSL2, GCC 14.2.0, GNU-EFI 3.0.18, QEMU 10.0.13, OVMF 4 MiB firmware and the default development profile with symbols. These are the build and validation commands. Both Git clones used local sources.

```sh
cd /home/wsl/PyOS
git clone --local . /home/wsl/PyOS-030-release
cd /home/wsl/PyOS-030-release
git -c protocol.file.allow=always -c submodule.runtime/micropython.url=/home/wsl/PyOS/runtime/micropython submodule update --init runtime/micropython
git submodule init
mkdir build
python3 tools/environment.py >build/environment.json
make JOBS=6 image
IDLE_SECONDS=60 python3 tools/report.py
python3 tools/package_windows.py
cd dist
sgdisk -v PyOS-0.3.0-x86_64.img
sgdisk -v PyOS-0.3.0-data.img
xorriso -indev PyOS-0.3.0-x86_64.iso -report_el_torito plain
sha256sum -c SHA256SUMS
sha256sum -c SCREENSHOTS.sha256
sha256sum -c PyOS-0.3.0-Windows-x86_64.zip.sha256
```

Use a new destination when reproducing. For a network checkout use `git submodule update --init runtime/micropython`. GPT identifiers and FAT metadata vary across builds. Verify the published files against the matching manifest.

## Test results

| Command invoked by the validation runner | Observed result |
|---|---|
| `make test test-graphics test-input test-storage` | 16 original, 7 graphics, 4 input and 15 hardware/storage Python tests passed. Native allocator, boot ABI and framebuffer bounds passed. |
| `python3 tests/boot/test_boot.py --all` | 318 checks passed. GPT and ISO text boots, reset under TCG and five native exception diagnostics. |
| `python3 tests/integration/test_debug.py` | GDB stopped at kernel_entry after UEFI with symbols loaded. |
| `python3 tests/desktop/modes.py` | Six configurations passed. ISO 1024×768, GPT 800×600, 1280×720, 1280×800, 1920×1080 and TCG 1024×768. |
| `python3 tests/desktop/interactive.py --screenshots` | 119 command and framebuffer checks passed without an attached data volume. |
| `python3 tests/storage/guest_storage.py` | Both transports passed raw byte comparisons on two boots each. 150 Unix and storage checks passed. Full-media and memory failure recovery passed separately. |
| `python3 tests/storage/persistence.py` | 39 first-boot and 89 second-boot checks passed. Both host inspections matched the exact files. |
| `IDLE_SECONDS=60 python3 tests/desktop/stress.py` | Passed interaction, graphics allocation, native usage and idle checks. |

The [storage harness](storage-testing.md) used new disposable raw images. It distinguished multiple disks, verified bounds, rejected read-only writes, detected corrupted GPT headers and invalid FAT geometry, reopened a fragmented file and checked long names. It cycled the SATA home mount four times, verified unchanged DMA claims, rejected busy unmounts, created and deleted 32 files, and truncated a 262,144-byte file to five bytes. A separate 256 MiB VM rejected a write with 161,286 of 161,286 clusters used, survived a failed 128 MiB heap allocation and read its configuration. Offline `fsck.fat -n` passed. Independent `mtype` checks verified moved, truncated and descriptor-written files. A host test injected a metadata write error and checked restoration of the old file.

A supplemental guest check detached only a disposable VirtIO device, temporarily limited the pool to zero available DMA bytes, observed FAILED with no remaining claims for the device, exercised a 40 ms failed-predicate deadline and explicitly reprobed after restoring pool capacity. The same addresses were reusable and sector zero was readable. This test uses a controlled allocation failure and timeout condition. It did not physically stall a controller. The recorded supplemental script can be rerun from the built checkout with `PYTHONPATH=tests/storage python3 build/validation-0.3.0/probe-check.py`.

### Persistence across fresh VMs

The first graphical boot used a marked GPT/FAT32 disk. QMP typed the following in PyEdit, saved it as `/home/user/persist.py`, browsed it with PyFiles and executed it in PyTerminal. Preferences changed to Aurora and Dark, and the hostname became `savedhost`. Both guest runs ended with normal shutdown.

```python
print('Persistent PyOS')
print(7*6)
```

The second QEMU process attached the same raw file without snapshots. It restored the hostname and both visual settings, reopened the matching script and printed `Persistent PyOS` and `42` again. PyDisk unmounted and remounted the partition read-only. After each shutdown `fsck.fat -n` passed and `mtype` matched all 36 script bytes, the 13-byte configuration `1 0 1 0 0 0 1` and the ten-byte hostname file including LF.

![First boot with saved desktop preferences](screenshots/desktop-persistence-boot1.png)
![The same script in PyFiles on the next boot](screenshots/desktop-persistent-files.png)

The [gallery](screenshots/README.md) contains 17 real guest framebuffer captures. The clean build's PNGs are also under `dist/screenshots`. Their independent manifest is `dist/SCREENSHOTS.sha256`.

## Observed performance

Measured on Debian WSL2 with QEMU 10.0.13, KVM, Q35, OVMF, one vCPU, 512 MiB and raw file disks. Each test used a read-only VirtIO boot disk and two additional 80 MiB disks on the indicated transport. The VirtIO test also traversed a PCIe root port. The host QEMU cache settings were left at defaults. App-level transfers used synchronous 64 KiB DMA bounce buffers. Multi-sector requests bypass the guest's 32-entry per-disk single-sector FIFO.

| Measurement | VirtIO Block | AHCI SATA |
|---|---:|---:|
| Host seconds from process setup to text prompt, runs 1 / 2 | 1.345 / 1.263 | 1.271 / 1.204 |
| Guest PCI enumeration | 0 ticks | 0 ticks |
| Guest controller initialization, including initial reads | 10 ms | 10 ms |
| Write 16 MiB and flush | 110 ms · 145.5 MiB/s | 120 ms · 133.3 MiB/s |
| Read and compare 16 MiB, then flush | 140 ms · 114.3 MiB/s | 160 ms · 100.0 MiB/s |
| DMA including boot device | 221,184 B | 212,992 B |
| Timer / keyboard / mouse IRQs at sample | 90 / 1 / 1 | 77 / 1 / 1 |
| AHCI MSI vector 64 | unused | 519 entries |

Each direction performed 256 operations at consecutive LBAs starting at 256. Both read loops had zero mismatches. After shutdown the host also checked sector 99 and the full 16 MiB payload. A zero-tick interval means the scan finished within a single 10 ms PIT interval. Timer granularity, VM scheduling, Python comparisons and the host page cache affect the results. These single-run measurements do not predict physical disk performance.

The SATA filesystem created 32 files of 2,000 bytes each in 150 ms (4.69 ms per file on average including directory growth), consuming 134 clusters. Its 629,248-byte FAT table recorded 602 lookups at the sample. The disk cache later held 5,632 bytes with 933 hits, 376 misses and zero FIFO evictions. Writes and unmounts invalidate entries. A separate portable test forced FIFO eviction. During 16 interleaved pointer moves and 4 KiB FAT write/read pairs, the graphical guest rendered 18 frames in 730 guest ms with 19 events, no drops and no reported errors. I/O is synchronous and can delay other windows.

## Launch instructions

In Windows PowerShell from the mirror or an extracted release ZIP, use the first creation command only once. Each launch starts a separate session. Shut down the prior VM before reusing its disk.

```powershell
cd E:\Code\PyOS
.\Launch-PyOS.bat --create-data
.\Launch-PyOS.bat
.\Launch-PyOS.bat --whpx --virtio --data data\home.img
.\Launch-PyOS.bat --tcg --ahci --data data\home.img
.\Launch-PyOS.bat --readonly
.\Launch-PyOS.bat --no-data
.\Launch-PyOS.bat --serial --tcg
```

Use these commands in Debian WSL. The disk creator refuses an existing destination.

```sh
cd /home/wsl/PyOS
python3 tools/data_disk.py data/home.img
python3 tools/run.py --data-disk data/home.img
python3 tools/run.py --ahci-disk data/home.img
python3 tools/run.py --readonly-disk data/home.img
python3 tools/run.py --iso
python3 tools/run.py --text
python3 tools/run.py --serial
```

See [persistent storage](persistent-storage-guide.md) for the exact configuration marker, home selection, manual mounting and backups. The data template contains the marker and empty user directory only. No personal disk or test files were packaged.

## Release files and integrity

The following files reside in both `/home/wsl/PyOS/dist/` and `E:\Code\PyOS\dist\`. The two raw images have different roles. Keep the system disk read-only. Only use a copy of the data template for writable storage.

| File | Bytes | SHA-256 |
|---|---:|---|
| `PyOS-0.3.0-x86_64.elf` | 4,652,664 | `5bee110ea584bb83b811145d6e934c7941bc89b00e6b082cf826d061082156d9` |
| `PyOS-0.3.0-x86_64.img` | 83,886,080 | `a397268602fc8f283e394753a1d26a0eb5bd5f226a7496fd73ce1879febebdf5` |
| `PyOS-0.3.0-x86_64.iso` | 72,286,208 | `39ad60bd54fb8f52a854df95f0df7c1178e2ff6358855d94521a6add71319cfb` |
| `PyOS-0.3.0-data.img` | 83,886,080 | `c72e4d6b84d16be748ae5e8d5a6774393181f4615ad45f29d01c1c6692d61ff8` |
| `PyOS-0.3.0-Windows-x86_64.zip` | 1,618,883 | `fd4c8ae8fed8886d983c479bf79884bdb92ec00dce08bfc29bcaa2bfab7ba21f` |

`SHA256SUMS` covers the ELF, images and ISO. The ZIP has its own `.zip.sha256` and the framebuffer gallery uses `SCREENSHOTS.sha256`. All matched in both locations. `BUILD-INFO.txt` records the compiler, flags, packages and Git revision. `RELEASE-NOTES.md`, the implementation report and licensing files accompany the binaries. The original 0.1.0 and 0.2.0 image hashes still match their archived manifests. Both new GPT layouts passed `sgdisk -v`. xorriso recorded a UEFI El Torito entry for `/efi.img` with zero load size because the ESP exceeds the 16-bit count. Both ISO boot paths passed on OVMF.

### Windows verification

Native QEMU 11.1 with EDK2, Q35 and 512 MiB was tested directly from the release files. WHPX and VirtIO wrote `cross-bus` plus LF into `/home/user/win.txt` on a separate disposable copy of the template. After a normal shutdown TCG and AHCI read the same file from `sda1`. Both runs completed `sync` and logged the storage stop. The host independently checked all ten bytes and ran `fsck.fat -n`. Separate extracted-ZIP tests checked first creation, default disk reuse through AHCI, read-only VirtIO, no data disk, window responsiveness and refusal to overwrite an existing file. The graphical smoke tests closed the QEMU window on disposable disks. The serial and persistence tests used guest shutdown.

### Diagnostics and limits

- QEMU for Windows printed `Ignoring request for interrupt vector 0` with WHPX. Boots, timed interrupts, serial commands and persistence succeeded. The TCG path did not show the warning. Pasting fast serial batches can drop input. The Windows serial test sent characters at a controlled rate.
- FAT32 has no journal, no Unix permissions and limited name support. Its file and per-table limits are 4 MiB. Replacement may need extra free space. The root, unmanaged settings and all files outside writable mounts remain volatile. Only trusted images and programs should be used.
- The guest shares one privileged interpreter and a 64 MiB GC heap. It cannot preempt a blocked application. There is no ring 3, SMP, IOMMU isolation, native Unix ABI, general ACPI AML, MSI-X, NVMe, USB, network, sound or native GPU support. AHCI is limited to Q35-style LBA48 ATA disks, without ATAPI, NCQ or hotplug. These tests establish VM behavior only.
- The desktop stress case included rapid keyboard and mouse input, eight resizes, a 42,006-character edit, theme changes, five restarts and 400 cursor moves. The drag sample measured 33.03 FPS. During the 60.03-second idle observation, frames advanced from 55 to 115, heap usage from 6,769,216 to 6,769,248 bytes, native page allocations remained zero, and graphics buffers returned to 6,504,448 bytes. No input drops or decoder errors were reported. This short run cannot establish long-term leak freedom.

See [known limitations](known-limitations.md), [validation procedure](storage-testing.md) and the local logs under `build/validation-0.3.0/`. The recommended [0.4.0 milestone](roadmap.md) is protected address spaces, ring-3 execution and a checked syscall boundary for existing descriptor operations, followed by process lifecycle and scheduling.
