# PyOS 26.0 development roadmap

Keep [VERSION](../VERSION) at `26.0` until the project owner explicitly asks for a change. Track progress by tested capabilities and identify builds by Git revision and artifact checksums. Keep historical reports and release files under their original names.

PyOS boots through UEFI, initializes its own kernel, handles hardware interrupts and runs a Python desktop. It has a shell, a virtual filesystem, block drivers and an optional persistent home directory. The [current limits](known-limitations.md) matter most when more than one application is running.

## Implemented — isolated Python programs

The [kernel process manager](processes.md) runs ordinary Python programs and
the REPL at ring 3. Private page tables, a guarded stack, per-process heaps,
timer preemption, sleep, process controls and fault recovery work in QEMU.
The guest suite holds an unsaved document open while programs fault and busy
loops compete for CPU time. It checks memory reuse and continued editing.

## Implemented — multicore, files and windows

The scheduler brings up to eight Q35 CPUs online. The filesystem broker
provides private descriptor tables, working directories and path checks.
All eight built-in graphical clients run in separate address spaces.
Input decoding and block protocol workers restart on demand. Hardware
transports and the shell remain trusted. See [validation](process-validation.md).

## Next kernel work

1. Add supervisor page permissions, guarded kernel stacks and account-based
   authorization. Restrict privileged diagnostics before enabling untrusted logins.
2. Add process groups, signals, streaming pipes, a native executable loader and
   per-process SIMD state.
3. Extend driver isolation with IOMMU support, bounded asynchronous device
   queues and recovery for hardware failures.

## Further goals

| Capability | What a passing demonstration looks like |
|---|---|
| Reliable storage and recovery | Install to a blank virtual disk, boot without the ISO, save system settings and applications, then recover from an interrupted update. |
| Users and permissions | Two accounts have private home directories. The kernel enforces access rules even when an application bypasses the file manager. The filesystem supports ownership and permissions. |
| Shell and services | Start a background job, connect two live programs with a pipe, interrupt one with Ctrl+C, and restart a failed service without rebooting. |
| Networking | A VirtIO network driver obtains an address, resolves a name and fetches a test page over TCP. Add TLS and reliable time before online updates. |
| Applications and updates | Install a signed package with dependencies, launch it from the desktop, update it and revert to a known working copy. |
| Hardware support | Test USB input and storage, NVMe, sound, display acceleration and power management individually. Validate on spare hardware after the VM checks pass. |

A persistent system can use a read-only system image plus writable system state or a writable root filesystem. The current FAT32 home volume preserves documents and selected preferences. It does not provide Unix ownership or crash recovery.
