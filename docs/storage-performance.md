# Storage and archive behavior

Applications read immutable 64 KiB extents on demand. The former 128 MiB cache evicted library blocks during the measured multi-application sequence. The new cache grows lazily in 2 MiB slabs to a maximum of 384 MiB. Growth above 128 MiB requires at least 1 GiB currently free. All allocation stops before a new slab would breach the 384 MiB reserve. Current slabs are retained until a kernel restart. This is a memory tradeoff, especially when many application pages are resident.

The benchmark ended at 320 MiB of cache versus 128 MiB before. Archive read misses fell from 8551 to 5815 and hits rose from 22004 to 24785. The new archive includes compiled bytecode and original Python sources. Installed ext2 uses a similar cache. RAM boot bypasses the optical cache entirely. `pyperf io` reports timing in 10 ms ticks alongside reads, hits and block statistics.

In a disposable KVM regression, 256 sequential 64 KiB operations over 16 MiB took 80 ms write and 60 ms read on VirtIO, 90 ms write and 100 ms read on AHCI. Both comparisons found zero mismatches. These are guest timer observations with host caching and concurrent tests, not physical disk throughput. The guest test also reboots and checks data independently on the host. No claim of asynchronous queues, comprehensive latency percentiles or physical persistence is made.
