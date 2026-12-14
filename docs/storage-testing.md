# Storage validation

Use an initialized Debian checkout, QEMU with OVMF and the build dependencies. Keep Python assertions enabled. Tests create private raw files under temporary directories. No physical disk, live home image, mount privileges or snapshots are used.

```sh
make JOBS=6 image
make test-storage
python3 tests/storage/guest_storage.py
python3 tests/storage/persistence.py
IDLE_SECONDS=60 python3 tools/report.py
python3 tools/package_windows.py
```

The runner repeats those tests along with the existing unit, [boot](testing.md), GDB and [desktop](desktop-testing.md) suites. See `build/storage.log` and `build/persistence.log`. Direct test commands write their results to the terminal. `make release` also builds and packages the images.

- Portable tests check PCI/ACPI records, resource conflicts, DMA reuse, lifecycle errors, a controlled timeout, ring rollover, partition CRCs and bounds, FIFO eviction, FAT corruption, descriptor references and rollback after an injected sector error.
- Raw tests compare PCI IDs recursively against QMP. Two disks per bus distinguish content. The VirtIO run includes a PCIe bridge and a read-only device. A 512-byte pattern at LBA 99 and 256 consecutive 64 KiB transfers from LBA 256 are checked in the guest and independently in the host file across two QEMU processes per bus.
- The filesystem run combines MBR SATA with read-only, malformed FAT and corrupted GPT VirtIO disks. Both GPT headers are corrupted because firmware may repair a single damaged copy. The test verifies commands, reads a noncontiguous chain, exercises multi-cluster directories, remounts, truncation and cleanup. A separate 256 MiB VM uses a volume filled by mcopy and checks recovery from no space and failed heap allocation.
- The graphical test types a script into PyEdit, opens it through PyFiles, runs it through PyTerminal and changes preferences. A fresh QEMU process reuses the exact disk. It checks contents, execution, settings, PyDisk operations, input and redraws during storage work. QMP screendumps are losslessly encoded as PNG.
- After normal guest shutdown the host extracts the FAT extent using the BPB sector count. `fsck.fat -n` checks it offline. `mtype` compares files byte for byte. Host mock failures exercise policy boundaries only. No physical controller faults were induced.

For manual disposable fixtures use `python3 tools/data_disk.py data/test.img --layout mbr --fixtures`. Choose a new filename each time. Layouts are `blank`, `mbr`, `gpt`, `volume` and `malformed`. Size is in MiB. Use the default 80 MiB for the supported FAT geometry. Attach a normal image via `--readonly-disk` for a read-only test. The builder refuses existing targets.
