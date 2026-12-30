"""Unix98 pseudoterminals. A shared open description owns one endpoint."""

import struct
import pyhal

pairs = {}
LIMIT = 65536
PTMX = "/dev/ptmx"
PTS = "/dev/pts/"
TTY = "/dev/tty"


def fail(code):
    raise OSError(code, "pty")


def endpoint(path):
    return path in (PTMX, TTY) or path.startswith(PTS)


def lookup(p, path):
    if path == TTY:
        if not p.tty or p.tty.sid != p.sid or not p.tty.master:
            fail(6)
        return p.tty
    if path not in pairs:
        fail(2)
    return pairs[path]


def metadata(p, path):
    if path == PTMX:
        return 0, 0, 0o20666, 0x502
    if path == TTY:
        return 0, 0, 0o20666, 0x500
    pair = lookup(p, path)
    return pair.uid, pair.gid, 0o20620, 0x8800 + pair.number


class Pair:
    def __init__(self, p, number):
        self.uid, self.gid = p.uid, p.gid
        self.number = number
        self.path = PTS + str(number)
        self.master = self.locked = True
        self.slaves = self.sid = self.group = 0
        self.size = struct.pack("<4H", 24, 80, 0, 0)
        self.inp, self.out, self.line = bytearray(), bytearray(), bytearray()
        self.eof = False
        self.setattr(
            struct.pack(
                "<4IB19B",
                0x500,
                5,
                0xBF,
                0x8A3B,
                0,
                3,
                28,
                127,
                21,
                4,
                0,
                1,
                0,
                17,
                19,
                26,
                0,
                18,
                15,
                23,
                22,
                0,
                0,
                0,
            )
        )

    def setattr(self, data):
        self.attr = data
        self.iflag, self.oflag, _, self.lflag = struct.unpack_from("<4I", data)
        self.cc = data[17:]
        if not self.lflag & 2:
            self.inp.extend(self.line)
            self.line.clear()

    def signal(self, sig):
        from kernel.elf import running

        for q in running.values():
            if q.group == self.group and q.sid == self.sid:
                if sig == 18:
                    q.stopped = False
                q.pending.add(sig)

    def echo(self, data):
        if self.lflag & 8:
            self.out.extend(data)

    def feed(self, ch):
        cc = self.cc
        if ch == 13:
            if self.iflag & 128:
                return
            if self.iflag & 256:
                ch = 10
        elif ch == 10 and self.iflag & 64:
            ch = 13
        if self.lflag & 1 and ch and ch in (cc[0], cc[1], cc[10]):
            self.signal(2 if ch == cc[0] else 3 if ch == cc[1] else 20)
            if not self.lflag & 128:
                self.line.clear()
                self.inp.clear()
            self.echo(bytes([94, ch ^ 64]))
            return
        canonical = self.lflag & 2
        if canonical and ch:
            if ch in (cc[2], cc[3]):
                for _ in range(min(len(self.line), 1 if ch == cc[2] else len(self.line))):
                    self.line.pop()
                    self.echo(b"\b \b")
                return
            if ch == cc[4]:
                self.eof = not self.line
                self.inp.extend(self.line)
                self.line.clear()
                return
        if canonical and len(self.line) >= 4095 and ch != 10:
            return
        self.echo(b"\r\n" if ch == 10 and self.oflag & 5 == 5 else bytes([ch]))
        if canonical:
            self.line.append(ch)
            if ch == 10 or (ch and ch == cc[11]):
                self.inp.extend(self.line)
                self.line.clear()
        else:
            self.inp.append(ch)


def open_device(p, path, flags):
    if path == PTMX:
        for number in range(64):
            if PTS + str(number) not in pairs:
                break
        else:
            fail(28)
        pair = Pair(p, number)
        fd = p.allocate([PTMX, pair, flags])
        pairs[pair.path] = pair
        return fd
    pair = lookup(p, path)
    if pair.locked or not pair.master:
        fail(5)
    if p.uid not in (0, pair.uid):
        fail(13)
    fd = p.allocate([pair.path, pair, flags])
    pair.slaves += 1
    if not flags & 256 and p.sid == p.pid and not pair.sid and not p.tty:
        pair.sid, pair.group, p.tty = p.sid, p.group, pair
    return fd


def close(item):
    path, q = item[:2]
    if path == PTMX:
        q.master = False
        q.signal(1)
        q.signal(18)
    else:
        q.slaves -= 1
    if not q.master and not q.slaves:
        pairs.pop(q.path, None)


def ready(item):
    path, q = item[:2]
    if path == PTMX:
        return (1 if q.out else 0) | (4 if len(q.inp) < LIMIT else 0) | (0 if q.slaves else 16)
    return (1 if q.inp or q.eof else 0) | (4 if len(q.out) < LIMIT else 0) | (0 if q.master else 16)


def io(p, t, item, read, ptr, n):
    path, q, flags = item
    if flags & 3 == (1 if read else 0):
        return -9
    if not n:
        return 0
    master = path == PTMX
    if read:
        if not master and q.sid == p.sid and p.group != q.group:
            if p.actions.get(21, (0,))[0] == 1 or t.maskbits & (1 << 20):
                return -5
            p.pending.add(21)
            t.retry = True
            return 0
        buf = q.out if master else q.inp
        raw = not master and not q.lflag & 2
        threshold = min(n, q.cc[6]) if raw else 1
        now = pyhal.ticks_ms()
        if raw and q.cc[5] and (buf or not threshold):
            if not getattr(t, "vtime", 0):
                t.vtime = now + q.cc[5] * 100
            if now >= t.vtime or not threshold and buf:
                threshold = 0
            elif not threshold:
                threshold = 1
        if len(buf) >= threshold or buf and (flags & 2048 or not q.master or not q.slaves):
            if not master and not raw:
                end = buf.find(b"\n")
                if end >= 0:
                    n = min(n, end + 1)
            data = bytes(buf[:n])
            p.put(ptr, data)
            del buf[: len(data)]
            t.vtime = 0
            return len(data)
        if master and not q.slaves:
            return -5
        if not master and (not q.master or q.eof):
            q.eof = False
            return 0
    elif not master:
        if not q.master:
            return -5
        limit = (LIMIT - len(q.out)) // 2
        if limit > 0:
            data = p.get(ptr, min(n, limit))
            q.out.extend(data.replace(b"\n", b"\r\n") if q.oflag & 5 == 5 else data)
            return len(data)
    else:
        data = p.get(ptr, min(n, 4096))
        done = 0
        for ch in data:
            if len(q.inp) + len(q.line) >= LIMIT or q.lflag & 8 and len(q.out) > LIMIT - 4:
                break
            q.feed(ch)
            done += 1
        if done:
            return done
    if flags & 2048:
        return -11
    t.retry = True
    return 0


def ioctl(p, item, cmd, arg):
    path, q = item[:2]
    master = path == PTMX

    def number():
        return int.from_bytes(p.get(arg, 4), "little")

    def send(v):
        p.put(arg, struct.pack("<I", v) if isinstance(v, int) else v)
        return 0

    if cmd == 0x5441 and master:
        fd = open_device(p, q.path, arg)
        if arg & 524288:
            p.cloexec.add(fd)
        return fd
    if cmd == 0x80045430 and master:
        return send(q.number)
    if cmd == 0x40045431 and master:
        q.locked = bool(number())
    elif cmd == 0x80045439 and master:
        return send(int(q.locked))
    elif cmd == 0x5401:
        return send(q.attr)
    elif cmd in (0x5402, 0x5403, 0x5404):
        q.setattr(p.get(arg, 36))
        if cmd == 0x5404:
            q.inp.clear()
            q.line.clear()
    elif cmd == 0x540B:
        if arg > 2:
            return -22
        if arg != 1:
            q.inp.clear()
            q.line.clear()
        if arg:
            q.out.clear()
    elif cmd == 0x5413:
        return send(q.size)
    elif cmd == 0x5414:
        size = p.get(arg, 8)
        if q.size != size:
            q.size = size
            q.signal(28)
    elif cmd == 0x540E:
        if p.pid != p.sid or q.sid not in (0, p.sid) or p.tty not in (None, q):
            return -1
        q.sid, q.group, p.tty = p.sid, p.group, q
    elif cmd == 0x5422:
        if p.tty != q:
            return -25
        p.tty = None
        if p.sid == p.pid:
            q.signal(1)
            q.sid = q.group = 0
    elif cmd == 0x541B:
        return send(len(q.out if master else q.inp))
    elif cmd in (0x540F, 0x5410, 0x5429):
        if not master and (p.tty != q or q.sid != p.sid):
            return -25
        if cmd != 0x5410:
            return send(q.group if cmd == 0x540F else q.sid)
        from kernel.elf import running

        g = number()
        if not any(x.group == g and x.sid == q.sid for x in running.values()):
            return -1
        q.group = g
    else:
        return -25
    return 0
