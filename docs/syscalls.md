# Application ABI

The kernel accepts a subset of Linux x86-64 program interfaces. Dynamic programs use the bundled ELF loader and guest libc. The native entry layer saves user registers. `kernel/elf.py` validates mappings, copies data and dispatches supported operations. `kernel/sandbox.py` mediates filtered requests. `kernel/unix.py`, `kernel/sockets.py`, `kernel/tty.py`, `kernel/signals.py` and `kernel/shm.py` implement additional families. Frozen programs use a separate bounded request interface.

When extending the ABI, determine the calling convention, structure sizes and lifetime from a small client. Test null and invalid pointers, integer bounds, truncation, access checks and partial results. Validate namespace and credential handling before entering common helpers. Use negative errno values at the syscall boundary and preserve the existing failure path for unknown calls.

Run `python3 tests/desktop/unix_runtime.py` and `python3 tests/desktop/permissions.py` with the full ISO. Re-run WebEngine tests after changing process creation, descriptors, IPC, memory mappings or sandbox policy. ABI coverage is workload-specific. There is no general POSIX or Linux binary compatibility certification.
