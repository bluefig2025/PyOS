# ProcFS and PyTop

`/proc` is a virtual read-only mount. Read its files with `cat`. These are PyOS formats.

| File | Measurement |
|---|---|
| `version`, `cpuinfo` | Build version, architecture, CPUID vendor and feature flags, online CPU count and sampled user ticks per CPU |
| `meminfo` | Physical map total, available pages and native allocations in bytes, supervisor arena capacity and mapped bytes |
| `uptime`, `tasks` | PIT seconds, cooperative task IDs, names, states and runs |
| `processes` | User PIDs, states, dispatch counts, preemptions and exit statuses |
| `devices`, `partitions` | Registry states and actual block geometry with table or partition type |
| `mounts`, `filesystems` | Current source, path, kind and access flags, and available implementations |
| `interrupts` | Controller mode, vector and cumulative native entries |
| `dma` | DMA owners, physical bases and lengths |
| `diskstats`, `blockcache` | Physical transfers and errors, resident clean sector bytes, hits, misses and evictions |

PyTop samples roughly twice a second. Physical usage is total minus available, including reservations. Heap usage counts mapped supervisor allocator pages. Graphic payload sums desktop surfaces. Device counts come from PCI inventory, unique bound driver names, parent disks and mounts. DMA sums claimed lengths. Cache adds clean sector payloads and resident FAT tables. IRQ totals sum routed vectors. Transfer counters exclude cache hits, and the task list shows scheduler activity. User CPU is the fraction of timer samples taken in user mode across all online CPUs. Short tasks can finish between samples. The CPU indicator excludes supervisor work. There are no per-PID directories.
