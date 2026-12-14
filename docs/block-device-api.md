# PyBlock

`Disk(controller, count, sector, readonly=False)` represents logical sectors of 512, 1024, 2048 or 4096 bytes. `capacity()` returns bytes. `physical` records the physical size when reported. `partition(index, start, count)` creates a bounded view that forwards to the parent. Both views validate requests. Sector indices are zero based.

| Call | Contract |
|---|---|
| `read_blocks(lba, count=1)` | Return bytes for a positive, in-range request up to 4 MiB. |
| `write_blocks(lba, data)` | Accept a nonempty integral number of sectors. Reject read-only and out-of-range writes before submission. |
| `flush()` | Issue supported device flush or honor the negotiated write-through mode. Offline devices raise. |
| `invalidate()` | Drop the underlying disk's clean sector cache. |

The driver receives `request(op,lba,n,data)` with 0 for reads, 1 for writes and 4 for flush. Data transfers split at 64 KiB. Requests are synchronous. `/proc/diskstats` counts dispatched data transfers and controller exceptions. Bounds failures and cache hits do not count as hardware transfers.

Single-sector reads enter a 32-sector FIFO per physical disk. Partitions share it. Multi-sector reads bypass it. Writes invalidate overlapping entries before submission, including on error. There is no deferred dirty data in this cache. FAT tracks dirty allocation sectors separately until each operation commits. Unmount synchronizes the volume then invalidates cached sectors. `/proc/blockcache` reports current payload, hits, misses and FIFO evictions.

`read_into(lba, buffer)` fills a caller-provided nonempty sector-aligned bytearray. It checks the complete range first and returns the byte count after bounded transfers. This avoids a second full-size result allocation. A transport failure can leave the beginning of the destination filled. `identifier` describes the PCI attachment and partition as documented under [DevFS](devfs.md). `removable` reflects ATA IDENTIFY where available and is otherwise unknown.
