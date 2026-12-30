"""Experimental, polled HID-over-I2C on firmware-declared Rull family devices."""

from drivers.digitizer import Reports
from kernel.binary import u


# Coreboot google/brya/variants/rull/overridetree.cb. Require all four
# identifiers. In particular, never scan arbitrary addresses on an I2C bus.
BUSES = {
    "I2C1": ("00:15.1", 0x54E9, 1, {"ELAN9004": 0x10, "GTCH7503": 0x40}),
    "I2C5": ("00:19.1", 0x54C6, 32, {"SYNA0000": 0x2C, "PNP0C50": 0x68}),
}


def candidate(d, resources):
    for bus, (slot, product, offset, devices) in BUSES.items():
        if (d.name, d.vendor, d.product) != (slot, 0x8086, product):
            continue
        matches = {(hid, addr) for b, hid, addr, speed in resources
                   if b == bus and devices.get(hid) == addr and speed == 400000}
        if len(matches) == 1:
            hid, addr = matches.pop()
            return bus, hid, addr, offset


def word(n):
    return n.to_bytes(2, "little")


def precision_command(command, data, rid):
    # HID-over-I2C SET_REPORT, Feature, including the extended ID if needed.
    if not command or not data or not 1 <= rid <= 255:
        raise ValueError("invalid HID mode register or ID")
    prefix = word(command) + bytes((0x30 | min(rid, 15), 3))
    if rid >= 15:
        prefix += bytes((rid,))
    return prefix + word(data) + word(4) + bytes((rid, 3))


class Touch:
    name = "i2c-hid"
    disks = ()

    @staticmethod
    def match(d):
        return bool(getattr(d, "touch_device", None))

    def __init__(self, d, registry):
        self.d, self.registry = d, registry
        self.bus, self.hid, self.address, self.offset = candidate(d, registry.acpi["i2c"])
        self.saved = None
        self.next_poll = self.errors = self.reports = 0
        self.disabled = False
        self.last_error = ""
        self.mode = "default"
        self.basic = bool(registry.flags & 524288)
        self.previous = None
        self.fast_until = 0

    def reg(self, off, *value):
        return self.hw.reg(self.base + off, 4, *value)

    def wait(self, off, mask, bits):
        start = self.hw.ticks_ms()
        for _ in range(10000):
            if self.reg(off) & mask == bits:
                return
            if self.hw.ticks_ms() - start >= 30:
                break
        raise OSError("I2C timeout at %x" % off)

    def enable(self, value):
        self.reg(0x6C, value)
        self.wait(0x9C, 1, value)

    def transfer(self, prefix, length):
        # DesignWare master, no DMA. Bound outstanding receive commands so
        # even a 16-entry RX FIFO cannot overflow while Python is preempted.
        if not 0 <= length <= 4096 or not 1 <= length + len(prefix) <= 4100:
            raise ValueError("I2C transfer size")
        r = self.reg
        self.wait(0x70, 1, 0)
        r(0x40)  # clear previous interrupt status
        result = bytearray()
        sent = 0
        total = len(prefix) + length
        start = self.hw.ticks_ms()
        for step in range(total * 16 + 10000):
            status = r(0x34)
            if status & 0x40:
                reason = r(0x80)
                r(0x54)
                raise OSError("I2C abort %x" % reason)
            if step % 32 == 0 and self.hw.ticks_ms() - start > 40 + length // 20:
                break
            fifo = r(0x70)
            if fifo & 8:
                if len(result) >= length:
                    raise OSError("I2C excess data")
                result.append(r(0x10) & 255)
            elif sent < total and fifo & 2 and sent - len(prefix) - len(result) < 8:
                cmd = prefix[sent] if sent < len(prefix) else 0x100
                if sent and sent == len(prefix):
                    cmd |= 0x400
                if sent + 1 == total:
                    cmd |= 0x200
                r(0x10, cmd)
                sent += 1
            elif status & 0x200 and sent == total and len(result) == length:
                r(0x60)
                return result
        raise OSError("I2C transaction timeout")

    def start(self):
        import pyhal

        self.hw = pyhal
        d = self.d
        kind, base = d.bars[0]
        if kind != "mmio" or base < 0x100000 or base & 4095:
            raise ValueError("I2C BAR missing")
        self.registry.resources.claim(d.name, "mmio", base, 4096)
        self.base = pyhal.iomap(base, 4096)
        d.config(4, 2, d.command | 2)
        r = self.reg
        if r(0xFC) != 0x44570140 or r(0x204) & 3 != 3:
            raise OSError("LPSS controller offline or in reset")
        if r(0x70) & 1 or r(0x88) & 3:
            raise OSError("I2C controller busy")
        self.saved = {off: r(off) for off in (0, 4, 0x1C, 0x20, 0x30, 0x6C)}
        self.enable(0)
        r(0x30, 0)
        r(0, 0x65)  # master, fast mode, repeated start, no slave
        r(4, self.address)
        if not r(0x1C) or not r(0x20):
            r(0x1C, 110)
            r(0x20, 160)
        self.enable(1)
        desc = self.transfer(word(self.offset), 30)
        if u(desc, 0, 2) != 30 or u(desc, 2, 2) != 0x100:
            raise ValueError("invalid HID descriptor")
        self.length = u(desc, 10, 2)
        size, register, command = (u(desc, n, 2) for n in (4, 6, 16))
        if not 3 <= self.length <= 512 or not 1 <= size <= 4096 or not register or not command:
            raise ValueError("HID register bounds")
        self.transfer(word(command) + b"\0\x08", 0)  # SET_POWER ON
        start = pyhal.ticks_ms()
        while pyhal.ticks_ms() - start < 20:
            pyhal.idle()
        self.transfer(word(command) + b"\0\x01", 0)  # HID RESET
        for _ in range(50):
            pyhal.idle()
            if self.transfer(b"", 2) == b"\0\0":
                break
        else:
            raise OSError("HID reset acknowledgement missing")
        self.decoder = Reports(self.transfer(word(register), size), self.bus == "I2C1")
        if self.bus == "I2C5":
            self.mode = "basic" if self.basic else "default"
            if self.decoder.input_mode and not self.basic:
                try:
                    cmd = precision_command(command, u(desc, 18, 2), self.decoder.input_mode)
                    self.transfer(cmd, 0)
                    self.mode = "precision requested"
                except (ValueError, OSError) as err:
                    self.mode = "default (mode request failed)"
                    self.last_error = str(err)
        self.registry.touch.append(self)

    def read_sample(self):
        # A hybrid frame can span several input packets. Drain continuations
        # immediately, with a hard limit on work in any single desktop pass.
        for _ in range(3):
            data = self.transfer(b"", self.length)
            n = u(data, 0, 2)
            if n in (0, 2, 0xffff):
                return
            if not 2 < n <= self.length:
                raise OSError("invalid HID input length %d" % n)
            sample = self.decoder.decode(data[2:n])
            if sample is not None or not self.decoder.pending:
                return sample

    def poll(self):
        now = self.hw.ticks_ms()
        if self.disabled or now < self.next_poll:
            return
        self.next_poll = now + (10 if now < self.fast_until else 20)
        try:
            sample = self.read_sample()
            self.errors = 0
            if sample is None:
                return
            self.reports += 1
            if sample[0] == "contacts":
                if self.basic:
                    xy = sample[1][0][1:] if sample[1] else (-1, -1)
                    sample = ("pad", *xy, sample[3])
                else:
                    self.mode = "contact reports"
            if self.bus == "I2C5":
                # Coalesce idle reports, but never repeated relative movement.
                if sample == self.previous and (sample[0] != "relative" or not any(sample[1:3])):
                    return
                self.previous = sample
                self.fast_until = now + 160
                self.next_poll = now + 10
            return sample
        except (OSError, ValueError) as exc:
            self.last_error = str(exc)
            self.errors += 1
            self.next_poll = now + 250
            if self.errors >= 3:
                self.disabled = True
                self.registry.log("WARNING", self.hid + " stopped: " + self.last_error)
                return ("cancel", -1, -1, 0)

    def quiesce(self):
        self.stop()

    def stop(self):
        self.disabled = True
        if self in self.registry.touch:
            self.registry.touch.remove(self)
        if self.saved:
            self.enable(0)
            for off, value in self.saved.items():
                if off != 0x6C:
                    self.reg(off, value)
            self.enable(self.saved[0x6C] & 1)
            self.saved = None
        if hasattr(self, "base"):
            self.d.config(4, 2, self.d.command)
