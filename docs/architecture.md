# Architecture

The PE32+ removable-media loader at `EFI/BOOT/BOOTX64.EFI` loads a separate ELF64
kernel at physical/virtual 64 MiB. After terminating boot services it switches to
a private stack and invokes the SysV kernel entry. No EFI runtime service is used.
The kernel sets up its own identity mapping, descriptor tables, interrupt model,
physical allocator, and embedded runtime, then imports `kernel.main`.

PyKernel coordinates services in Python. PyInit prepares a RAM root, initializes [PyDriver](driver-framework.md), discovers PCI and ACPI, probes block storage, mounts the [PyFS volumes](vfs-architecture.md), publishes
dynamic system files and the utility registry, and registers PyShell. PyDesktop starts by default on a supported framebuffer. Applications
execute as Python code in the same interpreter; modules and filesystem are shared.
The scheduler is cooperative, not a process manager. Timer, keyboard and mouse IRQs do
not call Python. Input polling at interpreter-safe points advances scheduled tasks.

Native components are deliberately limited to work requiring machine instructions
or to runtime bootstrap: ELF/EFI interaction before Python exists; GDT/TSS/IDT and
IRQ stubs; CR3/page tables; physical bootstrap allocation; UART and port I/O;
volatile MMIO, bounded firmware reads, DMA copies and fences, GC root scanning; synchronous runtime hooks; bounded pixel loops for speed. Python
owns filesystem semantics, shell parsing, command behavior, scancode translation,
task policy, logging and framebuffer placement/scroll decisions.

Maintain the ABI in `hal/include/boot.h`. Do not move any bootstrap work into Python
until the interpreter has a heap and valid stack.

See [graphics architecture](graphics-architecture.md), [PyInput](input-subsystem.md),
[window lifecycle](window-manager.md) and [application development](application-development.md).
