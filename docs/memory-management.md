# Memory management

The bootloader reserves the kernel, heap, stack, boot record and map as EFI
LoaderData. The kernel only admits `EfiConventionalMemory` descriptors at or above
1 MiB and wholly below 4 GiB to its physical page allocator. Everything else
remains reserved, including ACPI, runtime firmware, loader/boot services, MMIO and
GOP framebuffer. Firmware pages are deliberately not reclaimed in this version.

The allocator validates map stride, descriptor alignment and overflow, rejects
overlapping usable regions, and defensively rejects heap/stack/map/framebuffer
overlaps. Up to 256 regions are recorded. A two-bit map encodes each frame as
free, an allocation head or a continuation. The allocator finds a contiguous
run and zeroes its memory before use. Release verifies alignment, bounds and the
entire recorded allocation before changing the map. Partial, double and oversized
releases fail. The scheduler frees each process allocation on exit, fault or kill.
The supervisor's raw `alloc_pages` interface still has no general free operation.

The supervisor identity-maps the first 4 GiB using 2 MiB pages in a private
four-level hierarchy. These broad supervisor mappings remain inaccessible at
ring 3. [User processes](processes.md) add a separate branch with 4 KiB leaves,
NX protection, private runtime memory and a stack guard. RAM above 4 GiB stays
outside the physical allocator.

Native kernel storage uses reserved static data and the physical allocator. The
supervisor GC manages its preallocated 64 MiB heap. User interpreters manage
private heaps within their process allocations.
Physical availability does not decrease per Python object; `gc.mem_alloc()` and
`gc.mem_free()` describe the runtime heap. `/proc/meminfo` and `free` report both
domains. `PhysicalTotal` sums loader, boot-service, runtime-service, conventional and ACPI RAM from
the map and excludes MMIO/holes; it need not equal the VM command-line RAM size.
`PhysicalAllocated` measures pages allocated since bootstrap, not boot reservations.

Python's `Budget` class is a portable optional accounting policy, not a physical
allocator or security mechanism. Tests compile the actual native allocator and
also verify a guest page allocation decreases live free memory by exactly 4096.
Safe oversized physical and GC allocations are tested to raise MemoryError and
leave the shell usable. The scheduler switches away from a retiring address space before
releasing its pages. A separate allocator lock serializes frame accounting
across CPUs. Kernel mappings still need finer permissions.

The kernel also installs uncached identity leaves for selected MMIO above the initial map, below 64 TiB. The static pool allows 32 additional page directories. The [DMA arena](dma-subsystem.md) is a separate 2 MiB reservation inside the kernel. It is never part of the Python heap or general page allocator. See `/sys/kernel/memmap` and `/sys/kernel/resources`.
