"""Modern VirtIO PCI transport, queue zero. One outstanding chain."""

from kernel.devices import wait
from kernel.dma import Buffer
from kernel.binary import put, u


class SplitQueue:
    def __init__(self, size):
        if size < 4 or size > 128 or size & (size - 1):
            raise ValueError("virtqueue size")
        self.size, self.index = size, 0
        self.busy = False

    def descriptors(self, spans):
        if self.busy or not 1 <= len(spans) <= self.size:
            raise ValueError("virtqueue unavailable")
        table = bytearray(16 * len(spans))
        for i, (address, length, writable) in enumerate(spans):
            put(table, i * 16, address, 8)
            put(table, i * 16 + 8, length)
            more = i + 1 < len(spans)
            put(table, i * 16 + 12, (2 if writable else 0) | int(more), 2)
            if more:
                put(table, i * 16 + 14, i + 1, 2)
        self.busy = True
        return table

    def complete(self, index, head, length, maximum):
        if not self.busy or index != (self.index + 1) & 65535 or head or not 1 <= length <= maximum:
            raise OSError("bad used element")
        self.index = index
        self.busy = False


class Transport:
    def __init__(self, d, r):
        import pyhal

        self.hw, self.d, self.r = pyhal, d, r
        self.reg = pyhal.reg
        self.common = None
        self.disks = []
        self.started = False

    def map(self):
        config = self.d.config
        regions = {}
        for typ, p in self.d.caps:
            if typ != 9:
                continue
            k = config(p + 3, 1)
            if not 1 <= k <= 4:
                continue
            size = config(p + 2, 1)
            if size < (20 if k == 2 else 16) or p + size > 256:
                raise ValueError("short vendor capability")
            bar = config(p + 4, 1)
            kind, base = self.d.bars[bar]
            off, length = config(p + 8), config(p + 12)
            if (
                kind != "mmio"
                or off + length > 1 << 32
                or length < (56, 2, 1, 8)[k - 1]
                or length > 1048576
            ):
                raise ValueError("bad capability window")
            self.r.resources.claim(self.d.name, "mmio", base + off, length)
            regions[k] = self.hw.iomap(base + off, length)
            if k == 2:
                self.mult = config(p + 16)
                self.notify_len = length
            if k == 4:
                self.cfg_len = length
        self.common, self.notify, self.isr, self.cfg = [regions[i] for i in range(1, 5)]

    def status(self, *value):
        return self.reg(self.common + 20, 1, *value)

    def reset(self):
        self.status(0)
        wait(lambda: self.status() == 0, "virtio reset")
        self.started = False

    def start_transport(self, wanted):
        self.map()
        self.d.config(4, 2, self.d.command | 0x406)
        self.reset()
        self.status(1)
        self.status(3)
        c, r = self.common, self.reg
        features = 0
        for i in (0, 1):
            r(c, 4, i)
            features |= r(c + 4, 4) << (32 * i)
        if not features & (1 << 32):
            raise OSError("VirtIO 1 required")
        self.features = features & (wanted | (1 << 32))
        for i in (0, 1):
            r(c + 8, 4, i)
            r(c + 12, 4, (self.features >> (32 * i)) & 0xFFFFFFFF)
        self.status(11)
        if self.status() & 8 == 0:
            raise OSError("features rejected")
        if not r(c + 18, 2):
            raise OSError("no queue")
        self.setup_queues()
        self.status(15)
        self.started = True

    def setup_queues(self):
        c, r = self.common, self.reg
        r(c + 22, 2, 0)
        self.q = SplitQueue(min(128, r(c + 24, 2)))
        offset = r(c + 30, 2) * self.mult
        if offset + 2 > self.notify_len:
            raise ValueError("notify outside BAR")
        self.notify += offset
        b = self.buf = Buffer(self.r, self.d.name, 8192 + 65536)
        b.write(2048, b"\x01\x00")
        r(c + 24, 2, self.q.size)
        for a, off in ((32, 0), (40, 2048), (48, 4096)):
            r(c + a, 4, b.base + off)
            r(c + a + 4, 4, 0)
        self.hw.fence()
        r(c + 28, 2, 1)

    def submit(self, spans, maximum):
        q, b = self.q, self.buf
        slot = q.index % q.size
        b.write(0, q.descriptors(spans))
        b.write(2052 + slot * 2, b"\0\0")
        self.hw.fence()
        b.write(2050, ((q.index + 1) & 65535).to_bytes(2, "little"))
        self.hw.fence()
        self.reg(self.notify, 2, 0)
        wait(lambda: u(b.read(4098, 2), 0, 2) != q.index, "virtqueue")
        self.hw.fence()
        done = b.read(4100 + slot * 8, 8)
        q.complete(u(b.read(4098, 2), 0, 2), u(done, 0), u(done, 4), maximum)
        self.reg(self.isr, 1)
        return u(done, 4)

    def stop(self):
        if any(d.busy() for d in self.disks):
            raise OSError("busy disk")
        self.quiesce()

    def quiesce(self):
        if self.common is not None:
            self.reset()
            self.d.config(4, 2, self.d.command)
        for d in self.disks:
            d.online = False
