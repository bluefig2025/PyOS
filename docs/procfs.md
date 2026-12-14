# ProcFS and PyTop

`/proc` is a virtual read-only mount. Read its files with `cat`. These are PyOS formats.

| File | Measurement |
|---|---|
| `version`, `cpuinfo` | Build version, architecture, CPUID vendor and feature flags, one active CPU |
| `meminfo` | Physical map total, available pages and native allocations in bytes, GC capacity and live heap counts |
| `uptime`, `tasks` | PIT seconds, cooperative task IDs, names, states and runs |
| `devices`, `partitions` | Registry states and actual block geometry with table or partition type |
| `mounts`, `filesystems` | Current source, path, kind and access flags, and available implementations |
| `interrupts` | Controller mode, vector and cumulative native entries |
| `dma` | DMA owners, physical bases and lengths |
| `diskstats`, `blockcache` | Physical transfers and errors, resident clean sector bytes, hits, misses and evictions |

PyTop samples about once per second. Physical usage is total minus available, including reservations. Heap usage comes from GC. Graphic payload sums desktop surfaces. Device counts come from PCI inventory, unique bound driver names, parent disks and mounts. DMA sums claimed lengths. Cache adds clean sector payloads and resident FAT tables. IRQ totals sum routed vectors. Transfer counters exclude cache hits, and the task list shows scheduler activity. CPU utilization is unavailable. There are no isolated processes or per-PID trees.
