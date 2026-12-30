# PyPerf

`pyperf` is available in the trusted PyShell. Application profiles also provide `/bin/pyperf` for PyTerminal. The read-only providers are visible at `/proc/pyperf-` followed by the query name.

| Command | Data |
|---|---|
| `pyperf top` | Point-in-time processes sorted by accumulated user preemption ticks |
| `pyperf processes` | State, slices, preemptions, exit status and CPU mask |
| `pyperf scheduler` | Passes, application dispatches, traps, aggregate pass time, maximum lateness, runnable threads, CPU ticks and supervisor tasks |
| `pyperf boot` | Recorded boot log, PCI and driver timing, relevant PyInit and X milestones |
| `pyperf graphics` | Frames, presents, regions, copied bytes, transfer time, heap, input queue and GC metrics |
| `pyperf io` | Archive occupancy, hits, reads and service latency plus device and block cache statistics |
| `pyperf interrupts` | Registered interrupt vectors and delivery counts |
| `pyperf memory` | Physical allocator and supervisor heap use, collection count and time |

In PyShell, run `pyperf record` before and after a workload, then `pyperf report`. The supervisor retains eight snapshots of at most 4096 characters each. In PyTerminal change to a writable directory first. `pyperf record` creates a new local `pyperf.log` with eight samples separated by 250 ms. It refuses an existing log. `pyperf report` reads a bounded amount from that file. The console ring and file are independent.

The PIT supplies coarse 10 ms time. Zero inside a short interval can mean less than one tick. User-mode samples and dispatch counts are not precise CPU durations. A supervisor pass includes user execution, system calls and possible device waits. No per-thread hardware cycle counter or exact context-switch cost is inferred. For host CPU use and elapsed time run `make bench` with the full image on a quiet machine.
