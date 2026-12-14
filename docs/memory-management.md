# Memory management

The bootloader reserves the kernel, heap, stack, boot record and map as EFI
LoaderData. The kernel only admits `EfiConventionalMemory` descriptors at or above
1 MiB and wholly below 4 GiB to its physical page allocator. Everything else
remains reserved, including ACPI, runtime firmware, loader/boot services, MMIO and
GOP framebuffer. Firmware pages are deliberately not reclaimed in this version.

The allocator validates map stride, descriptor alignment and overflow, rejects
overlapping usable regions, and defensively rejects heap/stack/map/framebuffer
overlaps. It tracks up to 256 regions; exceeding that limit is a boot failure,
not silently dropped memory. A 4 KiB-aligned bump allocation advances a real
region cursor and reduces the available count; it cannot return reserved pages.
Allocation zeroes actual RAM. There is no physical page free operation yet.

Virtual mappings are separate: a static four-level table hierarchy in kernel BSS
identity-maps the first 4 GiB using 2 MiB supervisor pages. These page tables are
part of the reserved kernel allocation. The kernel loads its own CR3 and does
not rely on the firmware's page tables. Initial mappings are broad RWX and do
not provide guard pages or per-process protection. RAM above 4 GiB is not
allocatable. The mapping is deliberately limited to the initial QEMU target.

Native kernel storage uses reserved static data and the physical allocator. The
MicroPython GC manages objects exclusively inside the preallocated 64 MiB heap.
Physical availability does not decrease per Python object; `gc.mem_alloc()` and
`gc.mem_free()` describe the runtime heap. `/proc/meminfo` and `free` report both
domains. `PhysicalTotal` sums loader, boot-service, runtime-service, conventional and ACPI RAM from
the map and excludes MMIO/holes; it need not equal the VM command-line RAM size.
`PhysicalAllocated` measures pages allocated since bootstrap, not boot reservations.

Python's `Budget` class is a portable optional accounting policy, not a physical
allocator or security mechanism. Tests compile the actual native allocator and
also verify a guest page allocation decreases live free memory by exactly 4096.
Safe oversized physical and GC allocations are tested to raise MemoryError and
leave the shell usable. Next work: reclamation, explicit allocation ownership,
page freeing, finer mappings, guards and W^X before process isolation.

The kernel also installs uncached identity leaves for selected MMIO above the initial map, below 64 TiB. The static pool allows 32 additional page directories. The [DMA arena](dma-subsystem.md) is a separate 2 MiB reservation inside the kernel. It is never part of the Python heap or general page allocator. See `/sys/kernel/memmap` and `/sys/kernel/resources`.
