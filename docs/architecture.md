# Architecture

[Installed system guide](installed-system.md) · PyOS 26.0 now supports a writable ext2 root, PyInit as PID 1, service control, persistent logs and a signed local package repository. The live boot path still uses a RAM root.

The PE32+ removable-media loader at `EFI/BOOT/BOOTX64.EFI` loads a separate ELF64
kernel at physical/virtual 64 MiB. After terminating boot services it switches to
a private stack and invokes the SysV kernel entry. No EFI runtime service is used.
The kernel sets up its own identity mapping, descriptor tables, interrupt model,
physical allocator, and embedded runtime, then imports `kernel.main`.

PyKernel coordinates services in Python. PyInit prepares a RAM root, initializes [PyDriver](driver-framework.md), discovers PCI and ACPI, probes block storage, mounts the [PyFS volumes](vfs-architecture.md), publishes
dynamic system files and the utility registry, and registers PyShell. PyDesktop starts by default on a supported framebuffer. The supervisor interpreter hosts the compositor, shell, hardware transports and
cooperative kernel services. Window applications, the PS/2 decoder, block
protocol processing and normal programs run in the [user runtime](processes.md) with
private CR3 mappings, separate CPython 3.13.5 state and timer-driven switching.
The native timer interrupt only saves state, acknowledges the controller and
selects a return frame. Keyboard and mouse IRQs enqueue bytes for later processing.

Native components are deliberately limited to work requiring machine instructions
or to runtime bootstrap: ELF/EFI interaction before Python exists; GDT/TSS/IDT and
IRQ stubs; CR3/page tables; physical bootstrap allocation; UART and port I/O;
volatile MMIO, bounded firmware reads, DMA copies and fences, interpreter and libc initialization; synchronous runtime hooks; bounded pixel loops for speed. Python
owns filesystem semantics, shell parsing, command behavior, scancode translation,
task policy, logging and framebuffer placement/scroll decisions.

Maintain the ABI in `hal/include/boot.h`. Do not move any bootstrap work into Python
until the interpreter has a heap and valid stack.

See [graphics architecture](graphics-architecture.md), [PyInput](input-subsystem.md),
[window lifecycle](window-manager.md) and [application development](application-development.md).
