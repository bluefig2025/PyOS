from kernel.devices import Device


def capabilities(read):
    p = read(52, 1)
    seen = set()
    caps = []
    while p:
        if p % 4 or p < 64 or p > 252 or p in seen:
            raise ValueError("bad PCI capability list")
        seen.add(p)
        caps.append((read(p, 1), p))
        p = read(p + 1, 1)
    return caps


def bars(read, count):
    result = {}
    i = 0
    while i < count:
        n = read(16 + 4 * i, 4)
        index = i
        kind = "port" if n & 1 else "mmio"
        addr = n & (~3 if n & 1 else ~15)
        if n & 7 == 4:
            i += 1
            if i >= count:
                raise ValueError("truncated BAR")
            addr |= read(16 + 4 * i, 4) << 32
        if addr:
            result[index] = (kind, addr)
        i += 1
    return result


class Function(Device):
    def __init__(self, bus, slot, fn, parent, ecam):
        super().__init__("%02x:%02x.%d" % (bus, slot, fn), "pci", "pci", parent)
        self.id = bus << 16 | slot << 11 | fn << 8
        self.ecam = ecam + (self.id << 4) if ecam else 0

    def config(self, offset, width=4, *value):
        import pyhal

        if (
            width not in (1, 2, 4)
            or offset < 0
            or offset % width
            or offset + width > (4096 if self.ecam else 256)
        ):
            raise ValueError("config space bounds")
        if self.ecam:
            return pyhal.reg(self.ecam + offset, width, *value)
        pyhal.port(0xCF8, 4, 0x80000000 | self.id | (offset & ~3))
        return pyhal.port(0xCFC + (offset & 3), width, *value)

    def inspect(self):
        r = self.config
        self.vendor, self.product = r(0, 2), r(2, 2)
        self.header = r(14, 1)
        self.code, self.rev = r(8) >> 8, r(8, 1)
        self.command, self.status = r(4, 2), r(6, 2)
        self.irq, self.pin = r(60, 1), r(61, 1)
        self.subsystem = r(44) if self.header & 127 == 0 else 0
        self.bars = bars(r, 2 if self.header & 127 else 6)
        if self.status & 16:
            self.caps = capabilities(r)
        self.ext = []
        if self.ecam and any(k == 16 for k, _ in self.caps):
            p = 256
            seen = set()
            while p:
                if p < 256 or p in seen or p % 4:
                    raise ValueError("invalid extended capability")
                seen.add(p)
                h = r(p)
                if h in (0, 0xFFFFFFFF):
                    break
                self.ext.append((h & 65535, p))
                p = h >> 20

    def describe(self, verbose=False):
        line = "%s %04x:%04x class=%06x %s %s" % (
            self.name,
            self.vendor,
            self.product,
            self.code,
            self.driver or self.state,
            self.error,
        )
        if verbose:
            line += "\n  rev=%x sub=%08x irq=%d pin=%d cmd=%x status=%x bars=%s caps=%s ext=%s" % (
                self.rev,
                self.subsystem,
                self.irq,
                self.pin,
                self.command,
                self.status,
                self.bars,
                self.caps,
                self.ext,
            )
        return line + "\n"


def scan(reg, info):
    import pyhal

    ecams = []
    for base, start, end in info.get("ecam", []):
        try:
            reg.resources.claim("pci", "mmio", base + (start << 20), (end - start + 1) << 20)
            pyhal.iomap(base + (start << 20), (end - start + 1) << 20)
            ecams.append((base, start, end))
        except Exception as err:
            reg.log("WARNING", "MCFG " + str(err))
    seen = set()
    # Firmware can hide LPSS function zero while still describing a device
    # on function one. Only check the extra function at declared slots.
    buses = {row[0] for row in info.get("i2c", ())}
    extra = {slot for slot, name in ((0x15, "I2C1"), (0x19, "I2C5")) if name in buses}
    pending = [(0, None)]
    result = []
    while pending:
        bus, parent = pending.pop()
        if bus in seen:
            continue
        seen.add(bus)
        ecam = 0
        for addr, a, b in ecams:
            if a <= bus <= b:
                ecam = addr
        for slot in range(32):
            check_one = bus == 0 and slot in extra
            last = 7
            for fn in range(8):
                if fn > last:
                    break
                d = Function(bus, slot, fn, parent, ecam)
                if d.config(0, 2) == 65535:
                    if fn == 0:
                        last = int(check_one)
                    continue
                try:
                    d.inspect()
                    result.append(reg.add(d))
                    if d.code >> 8 == 0x604:
                        secondary = d.config(25, 1)
                        if secondary and secondary <= d.config(26, 1):
                            pending.append((secondary, d.name))
                except Exception as e:
                    reg.log("ERROR", d.name + " PCI " + str(e))
                if fn == 0 and not d.config(14, 1) & 128:
                    last = int(check_one)
    return result
