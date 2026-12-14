# FAT32

`kernel/fat.py` validates the sector signature, BPB geometry, reserved area, cluster count, root chain, FAT size and active-copy flags. It checks the media byte, reserved entries, FSInfo signatures and free-count bounds. An unknown free count triggers a scan. A valid in-range FSInfo count is a hint, with candidate entries verified before use. Mirrored FATs must match. When mirroring is disabled the designated active table is used.

Directory traversal follows cluster chains with range, cycle and length checks. Lookup accepts short aliases and validated long names. Long entries must have the correct sequence, checksum and padding. Invalid long names fall back to a short alias. Creation accepts printable ASCII subject to FAT character restrictions, up to 255 characters within the VFS path limit. Unsupported Unicode names cannot be created reliably. Date fields use the earliest FAT date without an RTC.

## Mutation

Each operation stages changes under a single volume transaction. New content goes to free clusters. Replacing a file needs space for the new chain before reclaiming the old one. New directory clusters are initialized and linked, with dot entries for a new directory. Deletion marks all associated slots and releases the chain. Files are truncated to their new length. Multi-cluster directories and fragmented reads are supported.

Dirty allocation sectors are copied to the selected FATs. Directory and FSInfo updates follow. The driver keeps before-images and flushes the device. A recoverable exception restores in-memory allocation state and attempts reverse-order sector rollback. Rollback failure forces read-only mode. No complete cross-link scan, volume repair or journal is implemented. A power failure during these writes can leave inconsistent metadata.

Files and individual FAT tables have a 4 MiB limit, clusters at most 64 KiB and traversed chains at most 65,536 clusters. Memory pressure may lower practical limits. Read-only mounts reject mutation. See [Microsoft's format description](https://www.cs.fsu.edu/~cop4610t/assignments/project3/spec/fatspec.pdf), [mounting](persistent-storage-guide.md) and [independent checks](storage-testing.md).
