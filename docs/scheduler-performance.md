# Scheduler measurements

The application dispatcher previously allowed a long run of traps per client, then the X session unconditionally halted until the next interrupt, even after a client exhausted its budget with runnable work. The current loop returns a runnable indication after exhausting a quantum. The X loop can pump input and resume service immediately. An idle pass still halts. At more than four processes the time budget drops from 20 ms to one nominal 10 ms tick, with at most 512 iterations per application pass.

`pyperf scheduler` reports service passes, dispatches to native thread lanes, syscall traps and late timer deadlines. A late deadline compares the time a blocked thread was selected with the deadline it requested. It excludes event-only waits. The maximum covers the session and can be dominated by initialization. `pyperf top` and `pyperf interrupts` distinguish user tick consumption from interrupt activity. The diagnostic sampler remains bounded.

The aggregate startup and CPU observations are in [performance](performance.md). Input latency improved little on KVM and the same-container intermediate measurement was slightly faster than the final probe. The changes were tested together. No speedup is attributed solely to the scheduler. Single-supervisor serialization, 10 ms timer granularity and polled transports remain measurable limitations.
