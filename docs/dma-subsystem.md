# DMA

The native port reserves a 2 MiB, page-aligned static arena inside the kernel allocation. The CPU identity maps it below 4 GiB. Physical, virtual and device addresses coincide on this coherent x86-64 Q35 configuration without an IOMMU.

`kernel/dma.py` takes aligned first-fit spans, skipping existing `dma` claims and checking the inclusive device address limit. Default alignment is 4096 bytes. `Buffer` zeroes new allocations and checks offset and length. The native copy bridge verifies the whole access stays in the arena. A buffer never points a controller at the moving lifetime of a Python object. `pyhal.fence()` orders publication and completion.

The VirtIO queue uses 73,728 bytes per disk. Each active SATA port uses 69,632 bytes. See `/proc/dma` for owner, physical base in hex and byte count. Storage uses a contiguous bounce buffer, one request at a time. Stop engines before releasing claims. When quiescence fails, reserved buffers stay unavailable. There is no scatter allocator, non-coherent cache maintenance, address translation or DMA isolation.
