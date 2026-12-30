"""Local X11 core protocol for little-endian Xlib/XCB clients on display :0."""

import struct
import pyhal
from gui.window import Window
from kernel import processes


def pack(fmt, *fields):
    return struct.pack("<" + fmt, *fields)


def size(n):
    return (n + 3) & ~3


def pad(data):
    return data.ljust(size(len(data)), b"\0")


def integer(data, offset=4):
    return struct.unpack_from("<I", data, offset)[0]


class XWindow(Window):
    app = "x11"
    external_surface = True

    def __init__(self, desktop, spec, display, xid):
        super().__init__(desktop, spec)
        self.pid = display.proc.pid
        self.connection = display
        self.xid = xid
        self.title = "X11"
        self.minimum = (150, 100)
        self.frames = 0

    def route(self, e):
        if self.dialog:
            return super().route(e)
        if e.kind in ("MOUSE_DOWN", "MOUSE_UP", "MOUSE_MOVE", "KEY_DOWN", "KEY_UP"):
            code = {"KEY_DOWN": 2, "KEY_UP": 3, "MOUSE_DOWN": 4, "MOUSE_UP": 5, "MOUSE_MOVE": 6}[
                e.kind
            ]
            detail = (e.code + 8) & 255 if code < 4 else e.button if code < 6 else 0
            self.connection.event(
                self.xid,
                code,
                detail,
                pack(
                    "IIIIhhhhHB",
                    pyhal.ticks_ms() & 0xFFFFFFFF,
                    1,
                    self.xid,
                    0,
                    e.x + self.rect[0],
                    e.y + self.rect[1],
                    e.x,
                    e.y - 38,
                    0,
                    1,
                ),
            )

    def close(self):
        processes.discard(self.pid)

    def destroy(self):
        super().destroy()


class Display:
    def __init__(self, proc):
        self.proc = proc
        self.desktop = getattr(proc.c, "desktop", None)
        self.input = bytearray()
        self.output = bytearray()
        self.connected = False
        self.ready = False
        self.seq = 0
        self.windows = {}
        self.contexts = {}
        self.atoms = {
            b"WM_NAME": 39,
            b"STRING": 31,
            b"ATOM": 4,
            b"WM_CLASS": 67,
            b"WM_ICON_NAME": 37,
        }
        self.properties = {}

    def close(self):
        for win in list(self.windows.values()):
            if self.desktop and win.get("view") in self.desktop.windows:
                self.desktop.remove(win["view"])
        self.windows.clear()

    def send(self, packet):
        if len(self.output) + len(packet) > 1048576:
            raise OSError(105, "X11 output full")
        self.output.extend(packet)

    def setup(self):
        w, h = self.desktop.w, self.desktop.h
        info = pack("IIIIHH8BI", 1, 0x200000, 0x1FFFFF, 0, 4, 65535, 1, 2, 0, 0, 32, 32, 8, 255, 0)
        info += b"PyOS" + pack("BBB5xBBB5x", 1, 1, 32, 24, 32, 32)
        info += pack(
            "IIIII6HI4B",
            1,
            2,
            0xFFFFFF,
            0,
            0,
            w,
            h,
            w * 254 // 960,
            h * 254 // 960,
            1,
            1,
            3,
            0,
            0,
            24,
            1,
        )
        info += pack("BxH4xIBBHIIII", 24, 1, 3, 4, 8, 256, 0xFF0000, 0xFF00, 255, 0)
        self.send(pack("BBHHH", 1, 0, 11, 0, len(info) // 4) + info)
        self.ready = True

    def reply(self, body=b"", detail=0, data=b""):
        payload = pad(body.ljust(24, b"\0") + data)
        self.send(pack("BBHI", 1, detail, self.seq, (len(payload) - 24) // 4) + payload)

    def event(self, xid, code, detail, fields):
        mask = {2: 1, 3: 2, 4: 4, 5: 8, 6: 64, 12: 32768, 19: 131072}.get(code, 0)
        if self.windows.get(xid, {}).get("mask", 0) & mask:
            self.send(pack("BBH", code, detail, self.seq) + fields.ljust(28, b"\0"))

    def feed(self, data):
        if len(self.input) + len(data) > 524288:
            raise OSError(105, "X11 input full")
        self.input.extend(data)
        if not self.ready:
            if len(self.input) < 12:
                return
            order, ver, _, a, b = struct.unpack_from("<BxHHHH", self.input)
            if order != 108 or ver != 11:
                raise OSError(71, "X11 setup")
            count = 12 + size(a) + size(b)
            if len(self.input) < count:
                return
            del self.input[:count]
            self.setup()
        while len(self.input) >= 4:
            count = 4 * struct.unpack_from("<H", self.input, 2)[0]
            if not count:
                raise OSError(71, "X11 request length")
            if len(self.input) < count:
                break
            req = bytes(self.input[:count])
            del self.input[:count]
            self.seq = (self.seq + 1) & 65535
            try:
                self.request(req)
            except (ValueError, KeyError, IndexError, struct.error):
                self.send(pack("BBHIHB21x", 0, 2, self.seq, 0, 0, req[0]))

    def request(self, r):
        op, arg = r[:2]
        xid = integer(r) if len(r) >= 8 else 0

        def attrs(i):
            bits = integer(r, i)
            vals = {}
            for j in range(32):
                if bits & (1 << j):
                    i += 4
                    vals[j] = integer(r, i)
            return vals

        if op == 1:
            if xid in self.windows or len(self.windows) >= 32:
                raise ValueError()
            x, y, w, h = struct.unpack_from("<hhHH", r, 12)
            values = attrs(28)
            self.windows[xid] = dict(
                rect=(x, y, w, h), bg=values.get(1, 0), mask=values.get(11, 0), view=None
            )
        elif op == 2:
            if xid in self.windows:
                self.windows[xid]["mask"] = attrs(8).get(11, self.windows[xid]["mask"])
        elif op in (4, 10):
            entry = self.windows[xid]
            if entry["view"]:
                self.desktop.remove(entry["view"])
            entry["view"] = None
            if op == 4:
                del self.windows[xid]
        elif op == 8:
            entry = self.windows[xid]
            if entry["view"]:
                return
            view = self.desktop.launch("qt", proc=self.proc, wid=xid, xdisplay=self)
            if not view:
                raise ValueError()
            entry["view"] = view
            x, y, w, h = entry["rect"]
            view.resize(x, y, w, h + 38)
            view.title = entry.get("title", "X11")
            view.surface.fill(entry["bg"] & 0xFFFFFF)
            view.invalidate()
            self.event(xid, 19, 0, pack("II", xid, xid))
            self.event(xid, 12, 0, pack("IHHHH", xid, 0, 0, w, h))
        elif op == 3:
            self.reply(pack("IHBBIIBBBBIIIH2x", 3, 1, 0, 0, 0xFFFFFFFF, 0, 0, 1, 2, 0, 2, 0, 0, 0))
        elif op == 14:
            rect = (
                self.windows[xid]["rect"]
                if xid in self.windows
                else (0, 0, self.desktop.w, self.desktop.h)
            )
            self.reply(pack("IhhHHH", 1, *rect, 0), 24)
        elif op == 15:
            self.reply(pack("IIH", 1, 0, 0))
        elif op == 16:
            key = r[8 : 8 + struct.unpack_from("<H", r, 4)[0]]
            if key not in self.atoms and not arg:
                if len(self.atoms) >= 512:
                    raise ValueError()
                self.atoms[key] = 100 + len(self.atoms)
            self.reply(pack("I", self.atoms.get(key, 0)))
        elif op == 17:
            name = next((k for k, v in self.atoms.items() if v == xid), b"")
            self.reply(pack("H", len(name)), data=name)
        elif op == 18:
            atom, typ = struct.unpack_from("<II", r, 8)
            bits = r[16]
            content = r[24 : 24 + min(8192, integer(r, 20) * bits // 8)]
            if len(self.properties) >= 128:
                raise ValueError()
            self.properties[xid, atom] = (typ, bits, content)
            if atom in (39, self.atoms.get(b"_NET_WM_NAME")) and xid in self.windows:
                entry = self.windows[xid]
                entry["title"] = content.decode("utf8", "replace")[:64]
                if entry["view"]:
                    entry["view"].title = entry["title"]
                    entry["view"].invalidate()
        elif op == 19:
            self.properties.pop((xid, integer(r, 8)), None)
        elif op == 20:
            typ, bits, value = self.properties.get((xid, integer(r, 8)), (0, 0, b""))
            self.reply(pack("III", typ, 0, len(value) * 8 // bits if bits else 0), bits, value)
        elif op == 43:
            self.reply(pack("I", 1))
        elif op == 98:
            self.reply()
        elif op == 99:
            self.reply()
        elif op in (55, 56):
            if len(self.contexts) >= 512:
                raise ValueError()
            vals = attrs(12 if op == 55 else 8)
            self.contexts.setdefault(xid, {}).update(vals)
        elif op == 60:
            self.contexts.pop(xid, None)
        elif op in (61, 65, 67, 70, 72, 74, 76):
            entry = self.windows[xid]
            view = entry["view"]
            if not view:
                return
            s = view.surface
            color = self.contexts.get(integer(r, 8), {}).get(2, 0) & 0xFFFFFF
            s.clip = (0, 38, s.w, s.h - 38)
            try:
                if op == 61:
                    s.rect(0, 38, s.w, s.h - 38, entry["bg"] & 0xFFFFFF)
                if op in (67, 70):
                    for x, y, w, h in struct.iter_unpack("<hhHH", r[12:]):
                        (s.rect if op == 70 else s.outline)(x, y + 38, w, h, color)
                if op == 65:
                    prev = None
                    for x, y in struct.iter_unpack("<hh", r[12:]):
                        if (
                            prev
                            and 0 <= x < s.w
                            and 0 <= y < s.h
                            and 0 <= prev[0] < s.w
                            and 0 <= prev[1] < s.h
                        ):
                            s.line(prev[0], prev[1] + 38, x, y + 38, color)
                        prev = x, y
                if op in (74, 76):
                    x, y = struct.unpack_from("<hh", r, 12)
                    text = r[16 : 16 + arg] if op == 76 else r[18 : 18 + r[16]]
                    s.text(x, y + 24, text.decode("ascii", "replace"), color)
                if op == 72 and arg == 2:
                    w, h, x, y = struct.unpack_from("<HHhh", r, 12)
                    if x < 0 or y < 0 or x + w > s.w or y + h > s.h - 38 or 24 + w * h * 4 > len(r):
                        raise ValueError()
                    for i in range(h):
                        start = ((y + 38 + i) * s.w + x) * 4
                        s.data[start : start + 4 * w] = r[24 + i * w * 4 : 24 + (i + 1) * w * 4]
            finally:
                s.clip = s.bounds
            view.frames += 1
            view.invalidate()
        elif op not in (7, 12, 42, 45, 46, 127):
            self.send(pack("BBHIHB21x", 0, 1, self.seq, 0, 0, op))


def transfer(proc, t, n, a, b, c, d):
    _, display, flags = proc.fd(a)
    if n == 42:
        address = proc.get(b, min(c, 110))[2:].strip(b"\0")
        if address != b"/tmp/.X11-unix/X0" or not display.desktop:
            return -111
        display.connected = True
        return 0
    if n == 51 or n == 52:
        addr = b"\x01\0/tmp/.X11-unix/X0\0"
        proc.put(b, addr[: integer(proc.get(c, 4), 0)])
        proc.put(c, pack("I", len(addr)))
        return 0
    if n == 55:
        proc.put(d, pack("I", 0 if c == 4 else 1))
        return 0
    if n == 54:
        return 0
    if n not in (0, 1, 19, 20, 44, 45, 46, 47):
        return -38
    if not display.connected:
        return -107
    if n in (46, 47):
        msg = b
        b, c = struct.unpack("<QQ", proc.get(msg + 16, 16))
        if n == 47:
            proc.put(msg + 40, bytes(12))
    vec = (
        [(b, c)]
        if n in (0, 1, 44, 45)
        else [struct.unpack("<QQ", proc.get(b + i * 16, 16)) for i in range(min(c, 128))]
    )
    recv = n in (0, 19, 45, 47)
    if recv and not display.output:
        if flags & 2048 or d & 64:
            return -11
        t.retry = True
        return 0
    total = 0
    for ptr, length in vec:
        length = min(length, 262144 - total)
        if recv:
            length = proc.put(ptr, bytes(display.output[:length]))
            del display.output[:length]
        else:
            display.feed(proc.get(ptr, length))
        total += length
        if total >= 262144:
            break
    return total
