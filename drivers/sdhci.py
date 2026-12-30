"""Read-only, polled SDHCI. Single-block PIO at identification speed."""

import struct
import pyhal
from kernel.block import Disk
from kernel.devices import wait


class SDHost:
    name = "sdhci"

    @staticmethod
    def match(d):
        return d.code >> 8 == 0x0805

    def __init__(self, d, r):
        self.d, self.r = d, r
        self.disks = []
        self.active = False

    def reg(self, offset, width=4, *value):
        if offset < 0 or offset + width > 256 or offset % width:
            raise ValueError("SDHCI register bounds")
        return pyhal.reg(self.base + offset, width, *value)

    def status(self, mask, cmd):
        def done():
            bits = self.reg(48)
            if bits & 0xFFFF8000:
                raise OSError("SDHCI CMD%d status %08x" % (cmd, bits))
            return bits & mask

        wait(done, "SDHCI CMD%d" % cmd, 1200)
        self.reg(48, 2, mask)

    def send(self, cmd, arg=0, flags=26, data=False):
        if cmd not in (0, 1, 2, 3, 7, 8, 9, 16, 17, 41, 55) or (data and cmd not in (8, 17)):
            raise ValueError("SD command denied")
        wait(lambda: not self.reg(36) & 3, "SDHCI inhibit")
        self.reg(48, 4, 0xFFFFFFFF)
        if data:
            self.reg(4, 4, 512 | 1 << 16)
        self.reg(8, 4, arg)
        self.reg(12, 4, (cmd << 24) | (flags << 16) | ((32 << 16) | 18 if data else 0))
        self.status(1, cmd)
        if data:
            self.status(32, cmd)
            buf = struct.pack("<128I", *(self.reg(32) for _ in range(128)))
            self.status(2, cmd)
            return buf
        if flags & 3 == 1:
            return sum(self.reg(16 + 4 * i) << (8 + i * 32) for i in range(4))
        if flags & 3 == 3:
            self.status(2, cmd)
        return self.reg(16)

    def start(self):
        kind, addr = self.d.bars[0]
        if kind != "mmio" or not addr or addr & 255:
            raise ValueError("SDHCI BAR")
        self.r.resources.claim(self.d.name, "mmio", addr, 256)
        self.base = pyhal.iomap(addr, 256)
        self.d.config(4, 2, (self.d.command | 0x402) & ~4)
        if not self.reg(36) & 65536:
            raise OSError("SDHCI card absent")
        caps = self.reg(64)
        version = self.reg(254, 2) & 255
        mhz = (caps >> 8) & (255 if version >= 2 else 63)
        if not mhz or not caps & 0x1000000:
            raise ValueError("SDHCI requires advertised base clock and 3.3 V")
        divider = 2
        while mhz * 1000 > 400 * divider:
            divider *= 2
        if divider > 256:
            raise ValueError("SDHCI clock range")
        self.reg(47, 1, 1)
        wait(lambda: not self.reg(47, 1) & 1, "SDHCI reset")
        self.active = True
        self.reg(56, 4, 0)
        self.reg(52, 4, 0x03FF003F)
        self.reg(41, 1, 15)
        self.reg(46, 1, 14)
        self.reg(44, 2, (divider << 7) | 1)
        wait(lambda: self.reg(44, 2) & 2, "SDHCI clock")
        self.reg(44, 2, self.reg(44, 2) | 4)
        pyhal.idle()
        self.send(0, 0, 0)
        mmc = bool(self.r.flags & 65536)
        if not mmc and self.send(8, 0x1AA) & 4095 != 0x1AA:
            raise ValueError("SD voltage or check pattern")

        def ready():
            if not mmc:
                self.send(55)
            self.ocr = self.send(1 if mmc else 41, 0x40FF8000, 2)
            return self.ocr >> 31

        wait(ready, "SDHCI power up", 2000)
        self.cid = self.send(2, 0, 9)
        if mmc:
            self.rca = 65536
            self.send(3, self.rca)
        else:
            self.rca = self.send(3) & 0xFFFF0000
        csd = self.send(9, self.rca, 9)
        self.send(7, self.rca, 27)
        self.sectors = bool(self.ocr & 0x40000000)
        if mmc:
            ext = self.send(8, data=True)
            if ext[179] & 7 or not self.sectors or ext[61]:
                raise ValueError("need eMMC 512-byte user area")
            count = int.from_bytes(ext[212:216], "little")
        elif csd >> 126 == 1 and self.sectors:
            count = (((csd >> 48) & 0x3FFFFF) + 1) * 1024
        elif csd >> 126 == 0 and not self.sectors:
            count = (
                (((csd >> 62) & 4095) + 1) << (((csd >> 47) & 7) + 2 + ((csd >> 80) & 15))
            ) // 512
            self.send(16, 512)
        else:
            raise ValueError("unsupported SD CSD")
        self.disks = [Disk(self, count, 512, True)]
        self.r.log("INFO", "SDHCI %s sectors=%d read-only" % ("MMC" if mmc else "SD", count))

    def request(self, op, lba, n, data):
        if op == 4:
            return
        if op or not self.active:
            raise OSError("SDHCI read-only or stopped")
        self.disks[0].check(lba, n)
        return b"".join(
            self.send(17, i if self.sectors else i * 512, data=True) for i in range(lba, lba + n)
        )

    def quiesce(self):
        if self.active:
            self.reg(44, 2, 0)
            self.active = False
        self.d.config(4, 2, self.d.command & ~4)

    def stop(self):
        if any(d.busy() for d in self.disks):
            raise OSError("busy disk")
        self.quiesce()
