# Historical PyOS 26.0 kernel validation (b132511)

A clean checkout of kernel source `b132511` and the pinned MicroPython
submodule passed `make image` and `IDLE_SECONDS=60 python3 tools/report.py`.
The Windows runs used the ZIP built from that exact disk. All results are
for QEMU Q35 virtual machines.

## Scheduling

The test started twice as many non-yielding jobs as CPUs. It checked every
PID for preemptions, sampled the per-CPU user ticks over approximately
350 ms of host time and checked that the allocator returned to its initial
usage after killing and collecting every job.

| Guest CPUs | Accelerator | Change in user ticks per CPU | Combined CPU mask |
|---:|---|---|---|
| 1 | KVM | 18 | `0x1` |
| 4 | KVM | 18, 36, 36, 36 | `0xf` |
| 8 | KVM | 18, 36, 36, 36, 36, 36, 36, 36 | `0xff` |
| 4 | TCG | 36, 72, 72, 72 | `0xf` |

CPU 0 also runs the supervisor. Counts depend on guest timing and are
evidence of scheduling progress, not a throughput comparison.

## Isolation and recovery

- Supervisor reads, code writes, stack execution and stack guard access
  faulted with page fault error codes 5, 7, 21 and 4. The desktop survived.
  The syscall probes rejected buffers crossing protected or unmapped regions.
- Identical virtual addresses held different values in two private heaps.
  Busy Python and native loops continued during editing and a third script.
  Tests filled all 32 slots, reused them and rejected stale PIDs.
- Killing Calculator left a separate editor's unsaved text intact. The
  two protected driver PIDs recovered after forced termination. Subsequent
  calls reached fresh processes.
- The filesystem suite verified independent working directories, shared
  offsets for duplicated descriptors, binary append, 35,000-byte transfers,
  denial of device access and protected writes, and cleanup after a kill.
- PyEdit initially exhausted its heap on a large document. After changing
  line rendering and undo history, the test edited and saved a 42,006-character
  document. The desktop stress run ended with zero input drops or decode errors.
  Native allocations were 4,227,072 bytes before and after the 60.03-second
  idle test, corresponding to the two persistent driver workers.

## Other regression coverage

46 Python unit tests, native ABI and allocator checks, 318 boot checks,
a GDB breakpoint, five display modes, 119 desktop checks, 52 workspace
checks and 150 Unix and storage checks passed. Both persistence boots passed
with 39 and 89 checks. The tests verified AHCI and VirtIO data from the
host and recovered from full media and heap exhaustion in a 256 MiB VM.
The build produced 20 checksummed guest captures.

## Windows

The extracted ZIP booted through `Launch-PyOS.bat --serial --no-data`
using the two-CPU default and again with `--tcg --cpus 4`. Both guests
ran two busy processes, wrote and read a temporary file, printed 42,
contained a ring 3 fault, collected both jobs and shut down. Automation
used paced LF input. Neither run attached the personal home image.

The supervisor still owns the compositor, command backend, VFS, hardware
transports and DMA. The system remains single-user with a privileged shell.
