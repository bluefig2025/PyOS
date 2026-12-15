# PyOS 26.0 development roadmap

Keep [VERSION](../VERSION) at `26.0` until the project owner explicitly asks for a change. Track progress by tested capabilities and identify builds by Git revision and artifact checksums. Keep historical reports and release files under their original names.

PyOS boots through UEFI, initializes its own kernel, handles hardware interrupts and runs a Python desktop. It has a shell, a virtual filesystem, block drivers and an optional persistent home directory. The [current limits](known-limitations.md) matter most when more than one application is running.

## First goal — a program can fail while the desktop keeps working

Today a Python script runs inside the same privileged interpreter as the desktop. A script that loops forever can prevent input and redraws. The cooperative scheduler only gets control back when the running code returns or yields.

1. Give the kernel a way to allocate, track and reclaim pages for each process. Keep kernel memory supervisor-only. Map code, data and a guarded stack with distinct permissions.
2. Launch a small test program in x86 user mode (ring 3). Give it a process ID and a minimal system call interface for writing to the terminal and exiting. Validate user memory ranges before accessing them.
3. Handle a user-mode fault by stopping only the offending process. Record the reason and return its memory and file descriptors. Preserve kernel diagnostics for genuine kernel faults.
4. Add timer-driven scheduling and process controls. Keep the desktop responsive while a test process loops, then stop that process from PyTop or the shell.
5. Run a Python program in a separate interpreter with its own heap and a restricted set of services. Move application drawing and input across a message interface. Built-in windows still share privileges until they are migrated.

The first demonstration should start a small program, print its PID, trigger an invalid memory access and leave an already-open editor usable. Repeat the launch to check that resources are reclaimed. Test a busy loop separately once preemption is available. Use disposable QEMU guests for both tests.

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
