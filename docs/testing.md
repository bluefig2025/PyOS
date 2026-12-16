# Test strategy and evidence

Run `make test` for portable Python unit tests and a host executable built from
the actual native allocator/bounds source. Host tests cover normalization, RAM
file lifecycle/handles/providers/errors, quoting/variables/dispatch, scheduler
sleep/events/cancellation/failure, logging, keyboard modifiers and budget accounting.
The native test checks boot ABI sizes, memory-map parsing, alignment, reserved
exclusion, overlap/overflow errors, exhaustion and framebuffer bounds/stride.

See [desktop validation](desktop-testing.md) for graphical tests.
Run `make test-boot` to build and boot both `.img` and `.iso`. The Python harness
uses QEMU serial sockets and QMP, not a simulated guest. Each test has a configurable
`BOOT_TIMEOUT` (default 45 seconds) and retains serial/stderr logs in `build/`.
No check is inferred from a printed success marker alone when behavior is testable.

The suite requires all boot stages through PyShell, sends the required command
smoke set, verifies file data after writes, copy/rename/remove outcomes, memory
statistics and allocator deltas, source imports, retained GC roots, REPL arithmetic,
Python application execution and exceptions, invalid commands/paths/arguments,
oversized GC/physical allocation recovery and framebuffer bounds rejection.
Scheduler tests inside the guest verify sleeping/completion/event/cancellation
and actual run counts. QMP injects keyboard keys and modifiers through QEMU PS/2,
checks history behavior, captures a real framebuffer and exercises scrolling.
Guest `shutdown` must terminate the QEMU process with status zero.

`python3 tests/boot/test_boot.py --all` additionally boots with TCG, runs a Python
application and checks platform reset. Five fresh boots induce native divide,
invalid-opcode, GP, page and double faults and require the expected exception
vector and panic diagnostic. All fault tests run on disposable VM images.
The `--all` suite triggers `panic` from PyTerminal and the text shell
with busy processes. It verifies a stable framebuffer, F5 and serial restart,
a fresh process table, the same CPU count and exactly one firmware boot.
A second panic tests Esc and serial halt. Disposable VirtIO and AHCI disks
verify persistence, RAM loss and refusal to restart after an unexpected
exception with writable storage. A RAM-only desktop exercises the Python
traceback and restart path. Native faults must ignore both restart inputs.

Retained outputs: `build/boot-*.log`, `build/qemu-*.log`,
`build/framebuffer-*.ppm`; `tools/ppm-to-png.py` can encode captures as PNG for
inspection. `docs/desktop-update-0.3.1.md` records actual executed results and
release hashes. Failure logs must be kept, and any failing criterion means the
release must not be declared validated until resolved or explicitly blocked.

Coverage limits: no physical hardware, USB, unusual firmware maps, large-memory
systems, sustained keyboard-ring overflow, arbitrary ACPI power control, CPU hotplug or real power-cut recovery. See [storage tests](storage-testing.md) for persistent media coverage. The RGB/BGR conversion and stride code is bounded,
but only the actual QEMU GOP format has graphical integration coverage.
