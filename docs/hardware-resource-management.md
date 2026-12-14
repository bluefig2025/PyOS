# Hardware resource ownership

`Resources.claim(owner, kind, start, length=1, shared=False)` records half-open intervals. Port space ends at 65536, IRQ space at 256. Overlap within a kind fails with the prior owner unless both requests explicitly share the identical range. `release(owner)` runs only after the device stops. `cat /sys/kernel/resources` prints inclusive hexadecimal ends. The PCI resource files show BAR bases. Drivers claim the ranges they actually use.

The native physical allocator admits conventional firmware RAM below 4 GiB under the [memory rules](memory-management.md). `/sys/kernel/memmap` lists original UEFI types and byte ranges. This is the handoff map, not a live free list. The firmware, kernel image, boot record, stack, runtime heap, framebuffer and ACPI tables stay reserved. DMA suballocations are scoped within the kernel's reserved arena. Port and IRQ claims have separate namespaces.

`pyhal.iomap` checks bounds and rejects overlaps with firmware RAM descriptors. It establishes uncached identity mappings in 2 MiB leaves and records up to 96 register windows. `reg` enforces the requested window, width and alignment. Mappings persist for this boot even after ownership is released. Python code is privileged. Ownership is a driver coordination rule, with no protection against malicious kernel code.
