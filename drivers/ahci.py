"""Q35 and VMware AHCI. Polled slot zero, one PRDT entry, LBA48."""

from kernel.binary import u, put
from kernel.workers import protocol
from kernel.devices import wait
from kernel.dma import Buffer
from kernel.block import Disk


class Port:
    name = "ahci"

    def __init__(self, hba, index):
        self.hba, self.index = hba, index
        self.base = hba.base + 256 + index * 128
        self.active = False
        self.sector = 512
        self.b = None

    def reg(self, off, *val):
        return self.hba.hw.reg(self.base + off, 4, *val)

    def stop(self):
        self.active = False
        self.reg(20, 0)
        self.reg(24, self.reg(24) & ~1)
        wait(lambda: not self.reg(24) & 0x8000, "AHCI CR")
        self.reg(24, self.reg(24) & ~16)
        wait(lambda: not self.reg(24) & 0x4000, "AHCI FR")

    def start(self, optical=False):
        self.stop()
        r = self.reg
        d = self.hba.d
        # QEMU Q35 supports larger ATAPI DMA transfers. Keep the 64 KiB
        # limit for ATA disks and other controllers, including physical ICH9.
        self.batch = 1
        if optical and (d.vendor, d.product, d.subsystem) == (0x8086, 0x2922, 0x11001AF4):
            self.batch = 4
        try:
            b = self.b = Buffer(self.hba.registry, d.name, 4096 + 65536 * self.batch)
        except MemoryError:
            if self.batch == 1:
                raise
            self.batch = 1
            b = self.b = Buffer(self.hba.registry, d.name, 4096 + 65536)
        for off, value in (
            (0, b.base),
            (4, 0),
            (8, b.base + 1024),
            (12, 0),
            (20, 0),
            (16, 0xFFFFFFFF),
            (48, 0xFFFFFFFF),
        ):
            r(off, value)
        r(24, r(24) | 16)
        r(24, r(24) | 1)
        self.active = True
        if optical:
            return
        ident = self.request(2, 0, 1, None)
        capacity, self.sector, physical, removable = protocol("identify", ident)
        disk = Disk(self, capacity, self.sector)
        disk.removable, disk.physical = removable, physical
        return disk

    def read_cd(self, lba, count):
        # ATAPI PACKET / READ(10). Slot zero and a single bounded DMA entry.
        if not self.active or not 1 <= count <= 32 * self.batch or not 0 <= lba < 2**32 - count:
            raise OSError("invalid optical request")
        size = count * 2048
        r, b = self.reg, self.b
        header = bytearray(32)
        put(header, 0, 5 | 32 | 65536)
        put(header, 8, b.base + 2048, 8)
        table = bytearray(144)
        table[:4] = b"\x27\x80\xa0\x01"
        table[5:7] = b"\xfe\xff"
        table[64] = 0x28
        table[66:70] = lba.to_bytes(4, "big")
        table[71:73] = count.to_bytes(2, "big")
        put(table, 128, b.base + 4096, 8)
        put(table, 140, size - 1)
        wait(lambda: not (r(32) & 0x88 or r(56) or r(52)), "ATAPI busy")
        b.write(0, header)
        b.write(2048, table)
        r(16, 0xFFFFFFFF)
        hw = self.hba.hw
        hw.fence()
        r(56, 1)
        wait(lambda: not r(56) & 1 or r(16) & 0x7D800000, "ATAPI CI", 3000)
        hw.fence()
        status, tfd, actual = r(16), r(32), u(b.read(4, 4), 0)
        r(16, 0xFFFFFFFF)
        hw.reg(self.hba.base + 8, 4, 1 << self.index)
        if status & 0x7D800000 or tfd & 1 or actual != size:
            raise OSError("ATAPI %x TFD %x read %d/%d" % (status, tfd, actual, size))
        return b.read(4096, size)

    def request(self, op, lba, n, data):
        if not self.active:
            raise OSError("AHCI port offline")
        r, b = self.reg, self.b
        size = n * self.sector
        header = bytearray(32)
        put(header, 0, 5 | (64 if op == 1 else 0) | (65536 if n else 0))
        put(header, 8, b.base + 2048, 8)
        table = bytearray(144)
        # Only the transport owns the command list, PRDT and physical buffers.
        fis = protocol("fis", op, lba, n)
        if (len(fis) != 20 or fis[:2] != b"\x27\x80" or
                fis[2] != {0:0x25, 1:0x35, 2:0xEC, 4:0xEA}[op] or
                fis[3] or fis[11] or any(fis[14:]) or
                fis[7] != (64 if op in (0,1) else 0) or
                u(fis,4,3) + (u(fis,8,3)<<24) != lba or
                u(fis,12,2) != (n if op in (0,1) else 0)):
            raise OSError("invalid ATA command")
        table[:20] = fis
        if n:
            put(table, 128, b.base + 4096, 8)
            put(table, 140, size - 1)
        try:
            wait(lambda: not (r(32) & 0x88 or r(56) or r(52)), "AHCI busy")
            b.write(0, header)
            b.write(2048, table)
            if data is not None:
                b.write(4096, data)
            r(16, 0xFFFFFFFF)
            self.hba.hw.reg(self.hba.base + 8, 4, 1 << self.index)
            self.hba.hw.fence()
            r(56, 1)
            wait(lambda: not r(56) & 1 or r(16) & 0x7D800000, "AHCI CI", 3000)
            self.hba.hw.fence()
            if r(16) & 0x7D800000 or r(32) & 1 or u(b.read(4, 4), 0) != size:
                raise OSError("AHCI port %d status %x TFD %x" % (self.index, r(16), r(32)))
            r(16, 0xFFFFFFFF)
            self.hba.hw.reg(self.hba.base + 8, 4, 1 << self.index)
            if n and op != 1:
                return b.read(4096, size)
        except Exception:
            self.stop()
            raise


class AHCI:
    name = "ahci"

    @staticmethod
    def match(d):
        return d.code == 0x010601

    def __init__(self, d, r):
        import pyhal

        self.hw, self.registry, self.d = pyhal, r, d
        self.disks, self.ports = [], []
        self.msi = None
        self.optical = None

    def start(self):
        kind, addr = self.d.bars[5]
        # VMware's virtual SATA HBA exposes up to 30 ports, with a 4 KiB
        # BAR. Keep the original bounded mapping on other controllers.
        span = 4096 if (self.d.vendor, self.d.product) == (0x15AD, 0x07E0) else 1024
        if kind != "mmio" or addr % span:
            raise ValueError("ABAR")
        self.registry.resources.claim(self.d.name, "mmio", addr, span)
        self.base = self.hw.iomap(addr, span)
        self.d.config(4, 2, self.d.command | 0x406)

        def reg(off, *v):
            return self.hw.reg(addr + off, 4, *v)

        self.cap = reg(0)
        if reg(36) & 1:
            reg(40, reg(40) | 2)
            wait(lambda: not reg(40) & 17, "BIOS ownership", 3000)
        reg(4, (reg(4) | 0x80000000) & ~2)
        self.pi = reg(12)
        ports = (span - 256) // 128
        if self.pi >> ports:
            raise ValueError("AHCI port outside mapped register range")
        for i in range(ports):
            if not self.pi & (1 << i):
                continue
            port = Port(self, i)
            if port.reg(40) & 15 != 3:
                continue
            if port.reg(36) == 0xEB140101 and self.hw.app(7) and not self.optical:
                from kernel.iso9660 import mount

                self.ports.append(port)
                try:
                    port.start(optical=True)
                    self.optical = mount(port.read_cd, self.hw)
                    self.optical.batch = port.batch
                except (OSError, ValueError) as err:
                    port.stop()
                    self.registry.log("WARNING", "ISO port %d: %s" % (i, err))
                continue
            if port.reg(36) != 0x101 or getattr(self.registry,"flags",0) & 128:
                continue
            self.ports.append(port)
            try:
                self.disks.append(port.start())
            except Exception as e:
                port.stop()
                self.d.error = "SATA %d %s" % (i, e)
                self.registry.log("ERROR", self.d.error)
        if self.ports and not self.disks and not self.optical:
            raise OSError(self.d.error)
        if self.disks:
            self.msi = self.registry.interrupts.msi(self.d, self.registry.resources)
            if self.msi:
                for disk in self.disks:
                    disk.controller.reg(16, 0xFFFFFFFF)
                    disk.controller.reg(20, 0x40000001)
                reg(8, self.pi)
                reg(4, reg(4) | 2)

    def stop(self):
        if self.optical or any(d.busy() for d in self.disks):
            raise OSError("busy disk")
        self.quiesce()

    def quiesce(self):
        if self.msi:
            reg = self.hw.reg
            reg(self.base + 4, 4, reg(self.base + 4, 4) & ~2)
            self.registry.interrupts.disable_msi(self.d, self.msi)
            self.msi = None
        for p in self.ports:
            p.stop()
        for d in self.disks:
            d.online = False
        self.d.config(4, 2, self.d.command)
