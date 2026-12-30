"""Polled xHCI for a directly attached read-only USB live system."""

import struct
import pyhal
from kernel.devices import wait
from kernel.dma import Buffer
from kernel.binary import u

TRB = struct.Struct("<QII")


class Ring:
    """One producer. The last TRB links back and toggles the cycle bit."""

    def __init__(self, host):
        self.buf = host.alloc()
        self.index, self.cycle = 0, 1

    def push(self, kind, pointer=0, status=0, flags=0):
        off = self.index * 16
        # Commit the ownership bit last, including when reusing a ring.
        self.buf.write(off, struct.pack("<QI", pointer, status))
        pyhal.fence()
        self.buf.write(off + 12, struct.pack("<I", kind << 10 | flags | self.cycle))
        self.index += 1
        if self.index == 255:
            self.buf.write(4080, TRB.pack(self.buf.base, 0, 6 << 10 | 2 | self.cycle))
            self.index = 0
            self.cycle ^= 1
        return self.buf.base + off


class XHCI:
    name = "xhci"

    @staticmethod
    def match(d):
        return d.code == 0x0C0330

    def __init__(self, d, registry):
        self.d, self.registry = d, registry
        self.disks = []
        self.optical = None
        self.running = False
        self.inputs = {}

    def alloc(self, size=4096):
        return Buffer(self.registry, self.d.name, size)

    def reg(self, off, *value):
        if not 0 <= off < 65536:
            raise ValueError("xHCI register bounds")
        return pyhal.reg(self.base + off, 4, *value)

    def addr(self, off, value):
        self.reg(off, value & 0xFFFFFFFF)
        self.reg(off + 4, value >> 32)

    def start(self):
        kind, addr = self.d.bars[0]
        if kind != "mmio" or not addr or addr & 4095:
            raise ValueError("xHCI BAR")
        self.base = pyhal.iomap(addr, 65536)
        self.registry.resources.claim(self.d.name, "mmio", addr, 65536)
        self.d.config(4, 2, self.d.command | 0x406)
        r = self.reg
        self.op = op = r(0) & 255
        caps = r(16)
        self.stride = 64 if caps & 4 else 32
        self.door = r(20) & ~3
        self.intr = intr = (r(24) & ~31) + 32
        slots, ports = min(32, r(4) & 255), r(4) >> 24
        if (
            not slots
            or not ports
            or op < 32
            or op & 3
            or self.door + slots * 4 >= 65536
            or intr + 32 > 65536
        ):
            raise ValueError("xHCI capabilities")
        ext = (caps >> 16) * 4
        for _ in range(64):
            if not ext:
                break
            cap = r(ext)
            if cap & 255 == 1:
                r(ext, cap | 1 << 24)
                wait(lambda: not r(ext) & 1 << 16, "xHCI firmware ownership")
                r(ext + 4, r(ext + 4) & 0xE0000000)
                break
            step = (cap >> 8) & 255
            if not step:
                break
            ext += 4 * step
        wait(lambda: not r(op + 4) & 2048, "xHCI not ready")
        r(op, 0)
        wait(lambda: r(op + 4) & 1, "xHCI halt")
        r(op, 2)
        wait(lambda: not (r(op) & 2 or r(op + 4) & 2048), "xHCI reset")
        if not r(op + 8) & 1:
            raise OSError("xHCI needs 4K pages")
        self.dcbaa = self.alloc()
        scratch = ((r(8) >> 27) & 31) | (((r(8) >> 21) & 31) << 5)
        if scratch > 128:
            raise OSError("xHCI scratchpad capacity")
        if scratch:
            array = self.alloc()
            for i in range(scratch):
                array.write(8 * i, struct.pack("<Q", self.alloc().base))
            self.dcbaa.write(0, struct.pack("<Q", array.base))
        self.commands = Ring(self)
        self.events, segment = self.alloc(), self.alloc()
        self.pos, self.cycle = 0, 1
        segment.write(0, TRB.pack(self.events.base, 256, 0))
        r(op + 56, slots)
        self.addr(op + 48, self.dcbaa.base)
        self.addr(op + 24, self.commands.buf.base | 1)
        r(intr + 8, 1)
        self.addr(intr + 24, self.events.base)
        self.addr(intr + 16, segment.base)
        pyhal.fence()
        self.running = True
        r(op, 1)
        wait(lambda: not r(op + 4) & 1, "xHCI run")
        self.registry.log("INFO", "xHCI running ports=%d slots=%d" % (ports, slots))
        for port in range(1, ports + 1):
            p = op + 1024 + 16 * (port - 1)
            if not r(p) & 1:
                continue
            try:
                if not r(p) & 2:
                    r(p, (r(p) & 0xE00) | 16)
                    wait(lambda: not r(p) & 16 and r(p) & 2, "USB reset")
                speed = (r(p) >> 10) & 15
                if not 1 <= speed <= 5:
                    raise ValueError("unsupported USB speed")
                self.registry.log("INFO", "USB port %d speed=%d" % (port, speed))
                device = Device(self, port, speed)
                device.configure()
            except (OSError, ValueError, MemoryError) as err:
                self.registry.log("WARNING", "USB port %d: %s" % (port, err))

    def event(self):
        off = 16 * self.pos
        if self.events.read(off + 12, 1)[0] & 1 != self.cycle:
            return
        pyhal.fence()
        ptr, status, ctrl = TRB.unpack(self.events.read(off, 16))
        self.pos += 1
        if self.pos == 256:
            self.pos = 0
            self.cycle ^= 1
        self.addr(self.intr + 24, self.events.base + 16 * self.pos | 8)
        return ptr, status, ctrl

    def submit(self, ptr, slot=0, endpoint=0):
        pyhal.fence()
        self.reg(self.door + 4 * slot, endpoint)
        deadline = pyhal.ticks_ms() + 3000
        for _ in range(500000):
            if pyhal.ticks_ms() >= deadline:
                break
            item = self.event()
            if not item:
                continue
            addr, status, ctrl = item
            typ = ctrl >> 10 & 63
            if typ == 34:
                continue
            if typ == 32 and addr in self.inputs:
                self.hid_event(addr, status)
                continue
            if typ not in (32, 33):
                raise OSError("xHCI event %d" % typ)
            code = status >> 24
            if code not in (1, 13):
                raise OSError("xHCI completion %d slot %d ep %d" % (code, slot, endpoint))
            if addr == ptr and typ == (32 if slot else 33):
                return (status & 0xFFFFFF) if slot else ctrl >> 24
        raise OSError("xHCI timeout slot %d ep %d" % (slot, endpoint))

    def command(self, kind, data=0, slot=0):
        return self.submit(self.commands.push(kind, data, 0, slot << 24))

    def hid_event(self, addr, status):
        dev = self.inputs.pop(addr)
        if status >> 24 in (1, 13):
            count = dev.length - (status & 0xFFFFFF)
            if 0 < count <= dev.length:
                dev.report(dev.buf.read(0, count))
            dev.queue()
        else:
            dev.release()
            self.registry.log(
                "WARNING", "USB %s endpoint stopped slot=%d code=%d" % (dev.mode, dev.slot, status >> 24)
            )

    def poll(self):
        if not self.running or not self.inputs:
            return
        for _ in range(24):
            item = self.event()
            if not item:
                break
            addr, status, ctrl = item
            if ctrl >> 10 & 63 == 32 and addr in self.inputs:
                self.hid_event(addr, status)

    def stop(self):
        if self.optical or self.inputs:
            raise OSError("live USB controller in use")
        self.quiesce()

    def quiesce(self):
        if self.running:
            self.reg(self.op, 0)
            wait(lambda: self.reg(self.op + 4) & 1, "xHCI halt")
            self.running = False
        self.d.config(4, 2, self.d.command & ~4)


class Device:
    def __init__(self, host, port, speed):
        self.host, self.speed = host, speed
        self.slot = host.command(9)
        if not 0 < self.slot <= 32:
            raise OSError("invalid USB slot")
        self.output, self.ctx, self.buf = host.alloc(), host.alloc(), host.alloc()
        host.dcbaa.write(self.slot * 8, struct.pack("<Q", self.output.base))
        self.rings = {}
        self.s = host.stride
        self.base = speed << 20
        self.port = port
        self.slot_context(1, 3)
        packet = 512 if speed >= 4 else 64 if speed == 3 else 8
        self.endpoint(1, 4, packet)
        host.command(11, self.ctx.base, self.slot)

    def slot_context(self, last, add):
        self.ctx.write(0, bytes(4096))
        self.ctx.write(4, struct.pack("<I", add))
        self.ctx.write(self.s, struct.pack("<II", self.base | last << 27, self.port << 16))

    def endpoint(self, ep, kind, packet, interval=0):
        if not 0 < packet <= 1024 or not 1 <= ep <= 31:
            raise ValueError("invalid USB endpoint")
        ring = self.rings[ep] = Ring(self.host)
        self.ctx.write(
            self.s * (ep + 1),
            struct.pack(
                "<IIQI",
                interval << 16,
                packet << 16 | kind << 3 | 6,
                ring.buf.base | 1,
                (packet << 16 | packet) if kind == 7 else min(packet, 1024),
            ),
        )

    def control(self, reqtype, request, value, index=0, size=0):
        if size > self.buf.size:
            raise ValueError("USB control buffer")
        if size:
            self.buf.write(0, bytes(size))
        setup = struct.pack("<BBHHH", reqtype, request, value, index, size)
        ring = self.rings[1]
        ring.push(2, int.from_bytes(setup, "little"), 8, 64 | (3 << 16 if size else 0))
        if size:
            ring.push(3, self.buf.base, size, 1 << 16)
        ptr = ring.push(4, flags=32 | (0 if size else 1 << 16))
        self.host.submit(ptr, self.slot, 1)
        return self.buf.read(0, size) if size else b""

    def configure(self):
        first = self.control(128, 6, 256, 0, 8)
        if len(first) != 8 or first[:2] != b"\x12\x01":
            raise ValueError("invalid USB device header")
        if self.speed == 1 and first[7] in (16, 32, 64):
            self.ctx.write(0, bytes(4096))
            self.ctx.write(4, struct.pack("<I", 2))
            self.ctx.write(2 * self.s + 4, struct.pack("<I", first[7] << 16))
            self.host.command(13, self.ctx.base, self.slot)
        dev = self.control(128, 6, 256, 0, 18)
        if len(dev) != 18 or dev[:2] != first[:2] or not dev[17]:
            raise ValueError("invalid USB device descriptor")
        info = dict(
            port=self.port,
            speed=self.speed,
            vendor=u(dev, 8, 2),
            product=u(dev, 10, 2),
            controller=self.host.d.name,
            interface="unbound",
        )
        self.host.registry.usb.append(info)
        header = self.control(128, 6, 512, 0, 9)
        if len(header) != 9 or header[0] != 9 or not header[5]:
            raise ValueError("USB configuration header")
        length = u(header, 2, 2)
        if not 9 <= length <= 4096 or header[1] != 2:
            raise ValueError("USB configuration")
        desc = self.control(128, 6, 512, 0, length)
        if len(desc) != length or desc[:9] != header:
            raise ValueError("inconsistent USB configuration")
        from drivers import usb_ecm, virtnet
        ecm = None
        if not virtnet.adapter and not any(d.vendor == 0x1af4 and d.product == 0x1041
                                          for d in self.host.registry.pci):
            ecm = usb_ecm.parse(desc)
            # Some bridges advertise RNDIS first and ECM second. Do not
            # change the configuration of a storage or HID device.
            if not ecm and dev[17] > 1 and dev[4] in (2, 0xef, 0xe0):
                for index in range(1, min(dev[17], 4)):
                    more = self.control(128, 6, 512 + index, 0, 9)
                    size = u(more, 2, 2)
                    if 9 <= size <= 4096:
                        ecm = usb_ecm.parse(self.control(128, 6, 512 + index, 0, size))
                        if ecm:
                            header = more
                            break
        offset, mode, endpoints = (length, "usb-ecm", ecm[-1]) if ecm else (0, None, {})
        while offset < length:
            n = desc[offset]
            if n < 2 or offset + n > length:
                raise ValueError("USB descriptor length")
            item = desc[offset : offset + n]
            offset += n
            if item[1] == 4 and n >= 9:
                if mode:
                    break
                if item[3]:
                    continue
                if item[5:8] == b"\x08\x06\x50":
                    mode = "storage"
                if item[5:7] == b"\x03\x01" and item[7] in (1, 2):
                    mode = "keyboard" if item[7] == 1 else "mouse"
                self.interface = item[2]
            if mode and item[1] == 5 and n >= 7:
                addr, attr = item[2], item[3] & 3
                ep = (addr & 15) * 2 + (addr >> 7)
                packet = u(item, 4, 2) & 2047
                if ep < 2 or addr & 112 or not 1 <= packet <= 1024 or ep in endpoints:
                    raise ValueError("invalid USB endpoint")
                if mode == "storage" and attr == 2:
                    endpoints[ep] = (6 if ep & 1 else 2, packet, 0)
                if mode != "storage" and attr == 3 and ep & 1:
                    period = (
                        min(15, max(0, item[6] - 1))
                        if self.speed >= 3
                        else min(10, 2 + max(1, item[6]).bit_length())
                    )
                    endpoints[ep] = (7, packet, period)
        if not endpoints or (mode == "storage" and pyhal.app(7) != 2):
            self.host.command(10, slot=self.slot)
            return
        self.slot_context(max(endpoints), 1 | sum(1 << ep for ep in endpoints))
        for ep, params in endpoints.items():
            self.endpoint(ep, *params)
        self.host.command(12, self.ctx.base, self.slot)
        self.control(0, 9, header[5])
        self.host.registry.log("INFO", "USB %s slot=%d" % (mode, self.slot))
        if ecm:
            usb_ecm.Ethernet(self, ecm)
        elif mode == "storage" and not self.host.optical:
            self.storage(endpoints)
        elif mode != "storage":
            self.hid(mode, endpoints)
        info["interface"] = mode

    def storage(self, endpoints):
        from kernel.iso9660 import mount

        self.rx = next((ep for ep in endpoints if ep & 1), 0)
        self.tx = next((ep for ep in endpoints if not ep & 1), 0)
        if not self.tx or not self.rx:
            raise OSError("USB bulk endpoints missing")
        # No transfer TRB crosses a 64 KiB boundary.
        self.bulk = self.host.alloc(131072)
        self.offset = -self.bulk.base & 65535
        self.tag = 0
        for _ in range(3):
            capacity = self.scsi(b"\x25" + bytes(9), 8)
            if capacity:
                break
            self.scsi(b"\x03\0\0\0\x12\0", 18)
        if not capacity:
            raise OSError("USB capacity unavailable")
        last, self.sector = struct.unpack(">II", capacity)
        if self.sector not in (512, 1024, 2048, 4096):
            raise ValueError("USB sector size")
        self.count = last + 1
        self.host.optical = mount(self.read_cd, pyhal)

    def transfer(self, ep, addr, size):
        ptr = self.rings[ep].push(1, addr, size, 32 | 4)
        return self.host.submit(ptr, self.slot, ep)

    def scsi(self, cdb, size):
        # Read-only SCSI transparent bulk-only transport, logical unit zero.
        if cdb[0] not in (3, 37, 40) or not 0 < size <= 65536:
            raise ValueError("USB read bounds")
        self.tag = (self.tag + 1) & 0xFFFFFFFF
        cbw = struct.pack("<4sIIBBB16s", b"USBC", self.tag, size, 128, 0, len(cdb), cdb)
        self.buf.write(0, cbw)
        if self.transfer(self.tx, self.buf.base, 31):
            raise OSError("short USB command")
        short = self.transfer(self.rx, self.bulk.base + self.offset, size)
        if self.transfer(self.rx, self.buf.base, 13):
            raise OSError("short USB status")
        sig, tag, left, status = struct.unpack("<4sIIB", self.buf.read(0, 13))
        if sig != b"USBS" or tag != self.tag:
            raise OSError("USB status mismatch")
        if status > 1 or left > size or short > size:
            raise OSError("USB bulk transport phase error")
        if status or left or short:
            return None
        return self.bulk.read(self.offset, size)

    def read_cd(self, lba, count):
        if lba < 0 or not 1 <= count <= 32:
            raise ValueError("USB ISO read bounds")
        first, skip = divmod(lba * 2048, self.sector)
        end = ((lba + count) * 2048 + self.sector - 1) // self.sector
        if end > self.count:
            raise OSError("USB media bounds")
        data = []
        while first < end:
            n = min(end - first, 65536 // self.sector)
            block = self.scsi(struct.pack(">BBIBHB", 40, 0, first, 0, n, 0), n * self.sector)
            if not block:
                raise OSError("USB read failed")
            data.append(block)
            first += n
        return b"".join(data)[skip : skip + count * 2048]

    def hid(self, mode, endpoints):
        self.mode = mode
        self.ep = next(iter(endpoints))
        self.length = min(endpoints[self.ep][1], 8)
        if self.length < (8 if mode == "keyboard" else 3):
            raise ValueError("short boot HID endpoint")
        self.pressed = []
        self.control(0x21, 11, 0, self.interface)
        self.queue()

    def queue(self):
        addr = self.rings[self.ep].push(1, self.buf.base, self.length, 36)
        self.host.inputs[addr] = self
        pyhal.fence()
        self.host.reg(self.host.door + self.slot * 4, self.ep)

    def release(self):
        if self.mode == "keyboard":
            for key in reversed(self.pressed):
                scan(key, 128)
            self.pressed = []
        else:
            self.report(bytes(3))

    def report(self, data):
        if self.mode == "mouse":
            if len(data) >= 3:
                dx, dy = struct.unpack_from("bb", data, 1)
                pyhal.usb_input(
                    256 | 8 | (data[0] & 7) | (16 if dx < 0 else 0) | (32 if dy > 0 else 0)
                )
                pyhal.usb_input(256 | (dx & 255))
                pyhal.usb_input(256 | (-dy & 255))
        elif len(data) == 8 and not any(0 < code < 4 for code in data[2:]):
            current = [code for i, code in enumerate(MODS) if data[0] & (1 << i)]
            current += [KEYS[k] for k in data[2:] if k in KEYS]
            for code in reversed(self.pressed):
                if code not in current:
                    scan(code, 128)
            for code in current:
                if code not in self.pressed:
                    scan(code, 0)
            self.pressed = current


def scan(code, flag):
    if code > 255:
        pyhal.usb_input(224)
    pyhal.usb_input((code & 127) | flag)


MODS = (29, 42, 56, 347, 285, 54, 312, 348)
KEYS = dict(
    enumerate(
        (
            30,
            48,
            46,
            32,
            18,
            33,
            34,
            35,
            23,
            36,
            37,
            38,
            50,
            49,
            24,
            25,
            16,
            19,
            31,
            20,
            22,
            47,
            17,
            45,
            21,
            44,
            2,
            3,
            4,
            5,
            6,
            7,
            8,
            9,
            10,
            11,
            28,
            1,
            14,
            15,
            57,
            12,
            13,
            26,
            27,
            43,
            43,
            39,
            40,
            41,
            51,
            52,
            53,
            58,
            59,
            60,
            61,
            62,
            63,
            64,
            65,
            66,
            67,
            68,
            87,
            88,
        ),
        4,
    )
)
KEYS.update(
    {
        73: 338,
        74: 327,
        75: 329,
        76: 339,
        77: 335,
        78: 337,
        79: 333,
        80: 331,
        81: 336,
        82: 328,
        88: 284,
    }
)
