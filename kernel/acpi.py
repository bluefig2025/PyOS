"""Static system description tables. No AML execution."""

from kernel.binary import u


def checked(b):
    if sum(b) & 255:
        raise ValueError("ACPI checksum")
    return b


def literal_ids(data):
    """Bounded inventory hints only. A byte pattern cannot establish _STA or resources."""
    names = set()
    pos = 36
    for _ in range(256):
        pos = data.find(b"\x08_HID", pos)
        if pos < 0:
            break
        pos += 5
        if data[pos : pos + 1] == b"\x0d":
            end = data.find(b"\0", pos + 1, pos + 18)
            if end > pos + 1:
                value = data[pos + 1 : end]
                if value.isalnum():
                    names.add(value.decode())
        elif data[pos : pos + 1] == b"\x0c" and pos + 5 <= len(data):
            value = int.from_bytes(data[pos + 1 : pos + 5], "big")
            vendor = "".join(chr(64 + ((value >> shift) & 31)) for shift in (26, 21, 16))
            if vendor.isalpha():
                names.add(vendor + "%04X" % (value & 65535))
    return sorted(names)


def _package(data, start):
    """Decode an AML PkgLength including the bytes occupied by the length."""
    lead = data[start]
    extra = lead >> 6
    length = lead & (15 if extra else 63)
    for i in range(extra):
        length |= data[start + 1 + i] << (4 + i * 8)
    if length <= extra + 1 or start + length > len(data):
        raise ValueError("bad AML package")
    return data[start + extra + 1 : start + length]


def i2c_resources(data):
    """Only literal Device / Name(_HID) / Name(_CRS, Buffer) resources.

    No AML execution or pairing an ID in one device with a different device.
    """
    result, cursor = [], 36
    for _ in range(512):
        pos = data.find(b"\x5b\x82", cursor)
        if pos < 0 or len(result) >= 32:
            break
        cursor = pos + 2
        try:
            dev = _package(data, cursor)
            if len(dev) > 16384 or b"\x5b\x82" in dev:
                continue
            hid = dev.index(b"\x08_HID\x0d") + 6
            name = dev[hid : dev.index(0, hid, hid + 10)].decode("ascii")
            if not name.isalnum() or not 7 <= len(name) <= 8:
                continue
            crs = dev.index(b"\x08_CRS\x11", hid) + 6
            buf = _package(dev, crs)
            width = {10: 1, 11: 2, 12: 4}[buf[0]]
            r = buf[1 + width :]
            if len(r) != u(buf, 1, width) or r[0] != 0x8E or r[5] != 1:
                continue
            end = u(r, 1, 2) + 3
            if (end > len(r) or end < 20 or r[end-1] or r[6] & 1 or
                    u(r, 7, 2) or u(r, 10, 2) != 6):
                continue
            bus = r[18:end-1].decode("ascii").split(".")[-1]
            addr = u(r, 16, 2)
            if bus.startswith("I2C") and len(bus) == 4 and 0x08 <= addr <= 0x77:
                result.append((bus, name, addr, u(r, 12)))
        except (KeyError, ValueError, IndexError):
            continue
    return result


def parse(read, base):
    r = checked(read(base, 20))
    if r[:8] != b"RSD PTR ":
        raise ValueError("RSDP signature")
    root, width = u(r, 16), 4
    if r[15] >= 2:
        length = u(read(base, 36), 20)
        if not 36 <= length <= 4096:
            raise ValueError("RSDP size")
        rsdp = checked(read(base, length))
        if u(rsdp, 24, 8):
            root, width = u(rsdp, 24, 8), 8

    def table(addr):
        size = u(read(addr, 36), 4)
        if not 36 <= size <= 1048576:
            raise ValueError("ACPI size")
        return checked(read(addr, size))

    t = table(root)
    if t[:4] != (b"XSDT" if width == 8 else b"RSDT") or (len(t) - 36) % width:
        raise ValueError("ACPI root")
    info = dict(root=t[:4].decode(), tables=[], cpus=[], io=[], iso={}, ecam=[], errors=[])
    seen = set()
    info["literal_hid_hints"] = []
    info["i2c"] = []
    for i in range(36, len(t), width):
        addr = u(t, i, width)
        if addr in seen:
            continue
        seen.add(addr)
        try:
            b = table(addr)
            key = b[:4].decode()
            info["tables"].append((key, addr, len(b)))
            if key == "APIC":
                lapic = u(b, 36)
                j = 44
                cpus, io, iso = [], [], {}
                while j < len(b):
                    typ, size = b[j], b[j + 1]
                    if size < 2 or j + size > len(b):
                        raise ValueError("MADT entry")
                    e = b[j : j + size]
                    if typ == 0 and u(e, 4) & 1:
                        cpus.append(e[3])
                    if typ == 9 and size >= 16 and u(e, 8) & 1:
                        info.setdefault("x2apic_ids", []).append(u(e, 4))
                    if typ == 1:
                        io.append((u(e, 4), u(e, 8)))
                    if typ == 2 and e[2] < 16:
                        iso[e[3]] = (u(e, 4), u(e, 8, 2))
                    if typ == 5:
                        lapic = u(e, 4, 8)
                    j += size
                info.update(dict(lapic=lapic, cpus=cpus, io=io, iso=iso))
            elif key == "MCFG" and (len(b) - 44) % 16 == 0:
                for j in range(44, len(b), 16):
                    if u(b, j + 8, 2) == 0 and b[j + 10] <= b[j + 11] and u(b, j, 8) % 1048576 == 0:
                        info["ecam"].append((u(b, j, 8), b[j + 10], b[j + 11]))
            elif key == "FACP":
                info["pm1a"] = u(b, 64)
                if len(b) >= 116:
                    info["power"] = dict(
                        events=u(b, 56), control=u(b, 64), event_bytes=b[88],
                        control_bytes=b[89], smi=u(b, 48), enable=b[52],
                        flags=u(b, 112), secondary=bool(u(b, 60) or u(b, 68)),
                    )
                dsdt = (u(b, 140, 8) if len(b) >= 148 else 0) or u(b, 40)
                if dsdt:
                    body = table(dsdt)
                    if body[:4] != b"DSDT":
                        raise ValueError("FADT DSDT signature")
                    info["tables"].append(("DSDT", dsdt, len(body)))
                    info["literal_hid_hints"].extend(literal_ids(body))
                    info["i2c"].extend(i2c_resources(body))
            elif key == "SSDT":
                info["literal_hid_hints"].extend(literal_ids(b))
                info["i2c"].extend(i2c_resources(b))
            elif key == "HPET":
                info["hpet"] = u(b, 44, 8)
        except (ValueError, IndexError) as err:
            info["errors"].append("%x %s" % (addr, err))
    info["literal_hid_hints"] = sorted(set(info["literal_hid_hints"]))[:256]
    return info


class Interrupts:
    def __init__(self, info, timer="PIT"):
        import pyhal

        self.hw = pyhal
        self.mode = "PIC"
        self.lines = {0: 32, 1: 33, 12: 44}
        self.pins = {}
        self.callbacks = {}
        self.last = {}
        self.timer = timer
        if timer != "PIT":
            self.mode = timer
        if timer == "x2APIC":
            # MMIO access to the LAPIC is unavailable in x2APIC mode.
            self.lines = {}
            return
        if not info.get("io") or not pyhal.features()[1] & 512:
            return
        io, first = info["io"][0]
        if io != 0xFEC00000 or info.get("lapic") != 0xFEE00000:
            return
        self.io = pyhal.iomap(io, 4096)
        lapic = pyhal.iomap(info["lapic"], 4096)
        dest = pyhal.reg(lapic + 32, 4) & 0xFF000000
        pyhal.reg(io, 4, 1)
        self.destination = dest >> 24
        limit = (pyhal.reg(io + 16, 4) >> 16) & 255
        for irq, vec in self.lines.items():
            gsi, flags = info["iso"].get(irq, (irq, 0))
            pin = gsi - first
            if not 0 <= pin <= min(limit, 119) or pin in self.pins.values():
                return
            self.pins[irq] = pin
        # Install routes masked. Switch controllers only after all checks.
        for irq, pin in self.pins.items():
            flags = info["iso"].get(irq, (0, 0))[1]
            entry = (
                self.lines[irq]
                | (8192 if flags & 3 == 3 else 0)
                | (32768 if flags & 12 == 12 else 0)
            )
            self.write(16 + 2 * pin, entry | 65536)
            self.write(17 + 2 * pin, dest)
        pyhal.apic(lapic)
        self.mode = "IOAPIC"
        for irq in self.lines:
            if irq or timer == "PIT":
                self.mask(irq, False)

    def write(self, n, x):
        self.hw.reg(self.io, 4, n)
        self.hw.reg(self.io + 16, 4, x)

    def mask(self, irq, disabled):
        if self.mode == "PIC":
            addr = 0x21 if irq < 8 else 0xA1
            bit = 1 << (irq % 8)
            self.hw.out8(addr, (self.hw.in8(addr) & ~bit) | (bit if disabled else 0))
        else:
            n = 16 + 2 * self.pins[irq]
            self.hw.reg(self.io, 4, n)
            self.write(n, (self.hw.reg(self.io + 16, 4) & ~65536) | (65536 if disabled else 0))

    def msi(self, d, resources):
        if self.mode != "IOAPIC":
            return None
        for typ, p in d.caps:
            if typ != 5:
                continue
            read = d.config
            control = read(p + 2, 2)
            if control & 1:
                raise OSError("MSI already active")
            for vector in range(64, 72):
                if vector not in self.lines.values():
                    break
            else:
                return None
            resources.claim(d.name, "irq", vector)
            self.lines[vector] = vector
            data = p + (12 if control & 128 else 8)
            saved = [(p + 2, 2, control), (p + 4, 4, read(p + 4)), (data, 2, read(data, 2))]
            if control & 128:
                saved.append((p + 8, 4, read(p + 8)))
            try:
                read(p + 4, 4, 0xFEE00000 | (self.destination << 12))
                if control & 128:
                    read(p + 8, 4, 0)
                read(data, 2, vector)
                read(p + 2, 2, (control & ~112) | 1)
            except Exception:
                self.disable_msi(d, (vector, saved))
                raise
            return vector, saved

    def disable_msi(self, d, handle):
        vector, saved = handle
        for off, n, value in saved:
            d.config(off, n, value)
        del self.lines[vector]
        self.callbacks.pop(vector, None)

    def register(self, irq, fn):
        self.last[irq] = self.hw.irqs(self.lines[irq])
        self.callbacks.setdefault(irq, []).append(fn)

    def poll(self):
        for irq, handlers in self.callbacks.items():
            count = self.hw.irqs(self.lines[irq])
            delta = count - self.last[irq]
            if delta:
                self.last[irq] = count
                for fn in handlers:
                    fn(delta)

    def report(self):
        clock = "" if self.timer == "PIT" else "%s timer vector=51 count=%d\n" % (
            self.timer, self.hw.irqs(51)
        )
        return clock + "".join(
            "%d %s vector=%d count=%d\n" % (i, self.mode, v, self.hw.irqs(v))
            for i, v in self.lines.items()
            if i or self.timer == "PIT"
        )
