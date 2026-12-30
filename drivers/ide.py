"""Polled, read-only ATAPI CD transport for compatibility-mode PCI IDE."""

from kernel.devices import wait
from kernel.iso9660 import mount, SECTOR


class PacketDrive:
    def __init__(self, hw, base, unit):
        self.io = hw.port
        self.words = hw.ide_read
        self.base = base
        self.select = 0xA0 | unit << 4
        self.control = base + 0x206

    def ready(self):
        # Read alternate status for the drive-select/command settling interval.
        for _ in range(4):
            self.io(self.control, 1)
        wait(lambda: not self.io(self.control, 1) & 0x80, "IDE busy", 2000)
        status = self.io(self.base + 7, 1)
        if status in (0, 255) or status & 0x21:
            raise OSError("ATAPI status %02x error %02x" % (status, self.io(self.base + 1, 1)))
        return status

    def identify(self):
        p, io = self.base, self.io
        io(p + 6, 1, self.select)
        for _ in range(4):
            io(self.control, 1)
        if io(p + 7, 1) in (0, 255):
            return False
        wait(lambda: not io(self.control, 1) & 0x80, "IDE selection")
        io(self.control, 1, 2)  # nIEN, polling only
        io(p + 7, 1, 0xA1)  # IDENTIFY PACKET DEVICE
        if not self.ready() & 8:
            return False
        ident = self.words(p, 512)
        self.ready()
        return ident[1] & 0x9F == 0x85 and ident[0] & 3 == 0

    def packet(self, command, size):
        p, io = self.base, self.io
        io(p + 1, 1, 0)
        io(p + 4, 1, 0)
        io(p + 5, 1, 0xF8)  # 31 sectors per PIO data phase (no zero byte count)
        io(p + 7, 1, 0xA0)
        if not self.ready() & 8 or io(p + 2, 1) & 3 != 1:
            raise OSError("ATAPI command phase")
        for i in range(0, 12, 2):
            io(p, 2, command[i] | command[i + 1] << 8)
        result = bytearray()
        while self.ready() & 8:
            length = io(p + 4, 1) | io(p + 5, 1) << 8
            if io(p + 2, 1) & 3 != 2 or not length or length & 1 or length > size - len(result):
                raise OSError("ATAPI invalid data phase")
            result.extend(self.words(p, length))
        if len(result) != size:
            raise OSError("ATAPI short transfer")
        return bytes(result)

    def read_cd(self, lba, count):
        if not 1 <= count <= 32 or not 0 <= lba <= 2**32 - count:
            raise OSError("invalid optical request")
        cmd = bytearray(12)
        cmd[0] = 0x28  # READ(10)
        cmd[2:6] = lba.to_bytes(4, "big")
        cmd[7:9] = count.to_bytes(2, "big")
        return self.packet(cmd, count * SECTOR)


class IDE:
    name = "ide-cd"

    @staticmethod
    def match(d):
        return (
            (d.vendor, d.product) in ((0x8086, 0x7010), (0x8086, 0x7111))
            and d.code >> 8 == 0x0101
            and bool(d.command & 1)
            and (d.code & 5) != 5
        )

    def __init__(self, device, registry):
        self.device, self.registry = device, registry
        self.optical = None
        self.disks = []

    def start(self):
        import pyhal

        d, r = self.device, self.registry
        for channel, base in ((1, 0x170), (0, 0x1F0)):
            if d.code & (1 << (2 * channel)):
                continue  # native PCI mode uses different registers
            r.resources.claim(d.name, "port", base, 8)
            r.resources.claim(d.name, "port", base + 0x206)
            for unit in (0, 1):
                drive = PacketDrive(pyhal, base, unit)
                try:
                    if not drive.identify():
                        continue
                    try:
                        self.optical = mount(drive.read_cd, pyhal)
                    except OSError:
                        # Consume a pending media-change notification and retry once.
                        drive.packet(bytes([3, 0, 0, 0, 18]) + bytes(7), 18)
                        self.optical = mount(drive.read_cd, pyhal)
                    r.log("INFO", "IDE %d:%d PyOS live CD" % (channel, unit))
                    return
                except (OSError, ValueError) as err:
                    r.log("WARNING", "IDE %d:%d: %s" % (channel, unit, err))
        r.log("DEBUG", "IDE has no matching live CD")

    def quiesce(self):
        pass  # No DMA or interrupts, all packets are synchronous.

    def stop(self):
        if self.optical:
            raise OSError("live CD in use")
