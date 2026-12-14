"""Contiguous allocations from the reserved identity-mapped arena."""


class Pool:
    def __init__(self, resources, base, size):
        self.r, self.base, self.end = resources, base, base + size

    def allocate(self, owner, size, align=4096, limit=0xFFFFFFFF):
        if align <= 0 or align & (align - 1) or size <= 0:
            raise ValueError("DMA dimensions")
        p = (self.base + align - 1) & -align
        for a, b in sorted((a, b) for _, k, a, b, _ in self.r.items if k == "dma"):
            if p + size <= a:
                break
            p = max(p, (b + align - 1) & -align)
        if p + size > min(self.end, limit + 1):
            raise MemoryError("DMA pool full")
        self.r.claim(owner, "dma", p, size)
        return p


class Buffer:
    def __init__(self, registry, owner, size):
        import pyhal

        self.hw = pyhal
        self.base = pyhal.physical(registry.pool.allocate(owner, size), size)
        self.size = size
        self.write(0, bytes(size))

    def address(self, offset, n):
        if offset < 0 or n < 1 or offset + n > self.size:
            raise ValueError("DMA bounds")
        return self.base + offset

    def write(self, offset, data):
        self.hw.dma_copy(self.address(offset, len(data)), data)

    def read(self, offset, n):
        return self.hw.dma_copy(self.address(offset, n), n)
