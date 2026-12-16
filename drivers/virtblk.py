from drivers.virtio import Transport
from kernel.block import Disk
from kernel.workers import protocol


class VirtBlock(Transport):
    name = "virtio-blk"

    @staticmethod
    def match(d):
        return d.vendor == 0x1AF4 and (
            d.product == 0x1042 or (d.product == 0x1001 and d.subsystem >> 16 == 2)
        )

    def start(self):
        self.start_transport(32 | 64 | 512)
        self.sector = 512
        for _ in range(8):
            gen = self.reg(self.common + 21, 1)
            size = self.reg(self.cfg, 4) + (self.reg(self.cfg + 4, 4) << 32)
            if self.features & 64:
                if self.cfg_len < 24:
                    raise ValueError("missing block size")
                self.sector = self.reg(self.cfg + 20, 4)
            if self.reg(self.common + 21, 1) == gen:
                break
        else:
            raise OSError("unstable capacity")
        count, sector, readonly = protocol("geometry", self.features, size, self.sector)
        if sector != self.sector or count * sector > size * 512 or readonly != bool(self.features & 32):
            raise OSError("invalid VirtIO geometry")
        self.disks = [Disk(self, count, sector, readonly)]

    def request(self, op, lba, n, data):
        if not self.started:
            raise OSError("queue stopped")
        if op == 4 and not self.features & 512:
            # Without FLUSH or CONFIG_WCE negotiated the device is write-through.
            return
        b = self.buf
        header = protocol("virtio", op, lba, self.sector)
        if (len(header) != 17 or int.from_bytes(header[:8], "little") != op or
                int.from_bytes(header[8:16], "little") != lba * self.sector // 512 or header[16] != 255):
            raise OSError("invalid block command")
        b.write(6144, header)
        spans = [(b.base + 6144, 16, False)]
        if n:
            if data is not None:
                b.write(8192, data)
            spans.append((b.base + 8192, n * self.sector, op == 0))
        spans.append((b.base + 6160, 1, True))
        expected = 1 + (n * self.sector if op == 0 else 0)
        try:
            length = self.submit(spans, expected)
        except Exception:
            self.reset()
            raise
        status = b.read(6160, 1)[0]
        if status or length != expected:
            raise OSError("virtio status %d length %d" % (status, length))
        if op == 0:
            return b.read(8192, n * self.sector)
