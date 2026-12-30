"""Local stream sockets and readiness queues for the x86-64 syscall ABI."""

import struct
import pyhal
from kernel import sockets

bound = {}
CAPACITY = 262144
CLOEXEC = 524288
NONBLOCK = 2048


def descriptor(p, item, flags):
    fd = p.allocate(item)
    if flags & CLOEXEC:
        p.cloexec.add(fd)
    return fd


# The sender may close its copy before the receiving process has run.
inflight = {}


def read_control(p, peer, addr, size):
    if not size:
        return []
    if size < 16 or size > 4096:
        raise OSError(22, "bad control size")
    raw = p.get(addr, size)
    pos = 0
    items = []
    while pos + 16 <= size:
        length, level, kind = struct.unpack_from("<Qii", raw, pos)
        if length < 16 or length > size - pos or (length - 16) % 4:
            raise OSError(22, "bad control record")
        if level != 1 or kind != 1:
            raise OSError(95, "unsupported control record")
        for i in range(pos + 16, pos + length, 4):
            item = p.fd(struct.unpack_from("<i", raw, i)[0])
            if item[0] in ("x11", "epoll") or item[0].startswith("/dev/"):
                raise OSError(95, "unsupported descriptor")
            if item[0] == "unix":
                # Prevent reference cycles through the receive queues.
                todo, seen = [item[1]], set()
                while todo:
                    endpoint = todo.pop()
                    if endpoint is peer or len(seen) >= 64 or endpoint.backlog:
                        raise OSError(40, "cyclic socket transfer")
                    if endpoint not in seen:
                        seen.add(endpoint)
                        for _, group in endpoint.rights:
                            todo.extend(x[1] for x in group if x[0] == "unix")
            items.append(item)
        pos += (length + 7) & ~7
    if len(items) > 253 or sum(inflight.values()) + len(items) > 1024:
        raise OSError(105, "too many passed descriptors")
    return items


def release(items):
    from kernel.elf import Application

    for item in items:
        key = id(item)
        inflight[key] -= 1
        if not inflight[key]:
            del inflight[key]
            Application.release_description(item)


def control(p, msg, opts, items=(), creds=None, flags=0):
    addr, capacity = struct.unpack("<QQ", p.get(msg + 32, 16))
    buf = b""
    if creds:
        if capacity < 28:
            flags |= 8
        else:
            buf = struct.pack("<Qiiiii4x", 28, 1, 2, *creds)[:capacity]
    fds = []
    try:
        if items:
            count = min(len(items), max(0, (capacity - len(buf) - 16) // 4))
            for item in items[:count]:
                try:
                    fd = descriptor(p, item, CLOEXEC if opts & 0x40000000 else 0)
                except OSError:
                    break
                fds.append(fd)
            if len(fds) < len(items):
                flags |= 8
            if fds:
                length = 16 + 4 * len(fds)
                buf += struct.pack("<Qii" + "i" * len(fds), length, 1, 1, *fds)
                buf = buf.ljust(min(capacity, (len(buf) + 7) & ~7), b"\0")
        if buf:
            p.put(addr, buf)
        p.put(msg + 40, struct.pack("<QI", len(buf), flags))
    except Exception:
        for fd in fds:
            p.close_fd(fd)
        raise


class Endpoint:
    def __init__(self, p):
        self.pid, self.uid, self.gid = p.pid, p.uid, p.gid
        self.netns = p.netns
        self.bound_key = None
        self.address = b"\1\0"
        self.queue = []
        # An edge-triggered watcher can miss a drain followed by another
        # write between two epoll_wait calls. Keep per-direction sequences.
        self.rx_epoch = self.tx_epoch = 0
        self.backlog = 0
        self.peer = None
        self.data = bytearray()
        self.records = []
        self.rights = []
        self.received = 0
        self.passcred = False
        self.eof = self.closed = False

    def close(self):
        if bound.get(self.bound_key) is self:
            del bound[self.bound_key]
        for pending in self.queue:
            pending.close()
        self.queue.clear()
        self.closed = True
        self.data.clear()
        self.records.clear()
        for _, items in self.rights:
            release(items)
        self.rights.clear()
        if self.peer:
            self.peer.eof = True
            self.peer = None

    def attach(self, items):
        if items:
            self.rights.append((self.received + len(self.data), items))
            for item in items:
                key = id(item)
                inflight[key] = inflight.get(key, 0) + 1

    def consume(self, size):
        self.received += size
        del self.data[:size]
        if self.rights and self.rights[0][0] < self.received:
            release(self.rights.pop(0)[1])

    def space(self):
        return CAPACITY - len(self.data) if len(self.records) < 1024 else 0

    def ready(self):
        if self.backlog:
            return int(bool(self.queue))
        if not self.peer:
            return 16
        return (
            int(bool(self.data or self.records or self.eof))
            | (8192 if self.eof else 0)
            | (20 if self.peer.closed else 4 if self.peer.space() else 0)
        )


def create(p, n, family, flags, proto, address):
    if family != 1:
        return -97
    if (flags & 15) not in ((1, 5) if n == 53 else (1,)) or proto:
        return -93
    s = Endpoint(p)
    a = descriptor(p, ["unix", s, flags], flags)
    if n == 41:
        return a
    try:
        s.peer = Endpoint(p)
        s.peer.peer = s
        b = descriptor(p, ["unix", s.peer, flags], flags)
        try:
            p.put(address, struct.pack("<ii", a, b))
        except Exception:
            p.close_fd(b)
            raise
        return 0
    except Exception:
        p.close_fd(a)
        raise


def copyaddr(p, ptr, length, value):
    size = int.from_bytes(p.get(length, 4), "little")
    p.put(ptr, value[:size])
    p.put(length, struct.pack("<I", len(value)))
    return 0


def syscall(p, t, n, fd, a, b, c, d, e):
    item = p.fd(fd)
    s, flags = item[1:]
    if n in (42, 49):
        if b < 3 or b > 110:
            return -22
        addr = p.get(a, b)
        if addr[:2] != b"\1\0":
            return -97
        if addr[2]:
            addr = addr.rstrip(b"\0") + b"\0"
        key = addr if addr[2] else (s.netns, addr)
        management = addr == b"\x01\x00/run/pyinit/control\x00"
        if n == 49:
            if management and p.pid != 1:
                return -13
            if addr[2:].strip(b"\0") == b"/tmp/.X11-unix/X0" and (
                not p.parent
                or p.parent is not getattr(getattr(p.c, "desktop", None), "server", None)
            ):
                return -13
            if key in bound or len(s.address) > 2:
                return -98
            s.address = addr
            s.bound_key = key
            bound[key] = s
            return 0
        if s.peer or s.backlog:
            return -106
        listener = bound.get(key)
        if (
            not listener
            and s.netns is None
            and not getattr(getattr(p.c, "desktop", None), "x11", False)
            and addr[2:].strip(b"\0") == b"/tmp/.X11-unix/X0"
        ):
            from desktop.x11 import Display, transfer

            s.close()
            item[:] = ["x11", Display(p), flags]
            return transfer(p, t, n, fd, a, b, c)
        if not listener or not listener.backlog:
            return -111
        if listener.uid != p.uid and not (management and listener.pid == 1):
            # The root browser delegates web views to one unprivileged
            # child. Only this child can join the root session's X socket.
            owner = getattr(p.parent, "xservice", None)
            if not (
                p.uid == 1000 and listener.uid == 0
                and addr[2:].strip(b"\0") == b"/tmp/.X11-unix/X0"
                and getattr(owner, "app", None) == "pybrowser"
                and p.parent.uid == 0
            ):
                return -13
        s.uid, s.gid, s.pid = p.uid, p.gid, p.pid
        if len(listener.queue) >= listener.backlog:
            return -11
        server = Endpoint(listener)
        server.address = addr
        s.peer, server.peer = server, s
        listener.rx_epoch += 1
        listener.queue.append(server)
        return 0
    if n == 50:
        if s.peer or len(s.address) == 2:
            return -22
        s.backlog = min(64, max(1, a))
        return 0
    if n in (43, 288):
        if not s.backlog:
            return -22
        if not s.queue:
            if flags & NONBLOCK:
                return -11
            t.retry = True
            return 0
        other = s.queue[0]
        if a:
            copyaddr(p, a, b, other.peer.address)
        opt = c if n == 288 else 0
        out = descriptor(p, ["unix", other, 1 | opt], opt)
        s.queue.pop(0)
        return out
    if n == 51:
        return copyaddr(p, a, b, s.address)
    if n == 55 and a == 1:
        if b == 16 and flags & 15 == 5:
            return copyaddr(p, c, d, struct.pack("<i", s.passcred))
        if b == 17 and s.peer:
            return copyaddr(p, c, d, struct.pack("<iii", s.peer.pid, s.peer.uid, s.peer.gid))
        values = {
            3: flags & 15,
            4: 0,
            7: CAPACITY,
            8: CAPACITY,
            30: int(bool(s.backlog)),
            38: 0,
            39: 1,
        }
        if b in values:
            return copyaddr(p, c, d, struct.pack("<i", values[b]))
        return -92
    if n == 54:
        if a == 1 and b == 16 and flags & 15 == 5:  # SO_PASSCRED
            if d < 4:
                return -22
            s.passcred = any(p.get(c, 4))
            return 0
        return -92
    if not s.peer:
        return -107
    if n == 52:
        return copyaddr(p, a, b, s.peer.address)
    if n == 48:
        if a > 2:
            return -22
        if a != 1:
            s.eof = True
        if a != 0:
            s.peer.eof = True
        return 0
    rights = []
    if n in (46, 47):
        msg = a
        if n == 46:
            rights = read_control(p, s.peer, *struct.unpack("<QQ", p.get(msg + 32, 16)))
        a, b = struct.unpack("<QQ", p.get(msg + 16, 16))
    if n in (0, 1, 44, 45):
        vec = [(a, b)]
    else:
        if b > 1024:
            return -22
        vec = [struct.unpack("<QQ", p.get(a + 16 * i, 16)) for i in range(b)]
    recv = n in (0, 19, 45, 47)
    opts = c if n in (44, 45, 46, 47) else 0
    if flags & 15 == 5:
        # SOCK_SEQPACKET pairs preserve record boundaries even for readv/writev.
        length = sum(size for _, size in vec)
        if not length and rights:
            return -22
        if not recv:
            if s.peer.eof or s.peer.closed:
                return -32
            if length > CAPACITY:
                return -90
            if s.peer.space() >= max(length, 1):
                data = b"".join(p.get(ptr, size) for ptr, size in vec if size)
                s.peer.attach(rights)
                s.peer.data.extend(data)
                s.peer.records.append((length, p.pid, p.ruid, p.rgid))
                s.peer.rx_epoch += 1
                return length
        elif s.records:
            size, pid, uid, gid = s.records[0]
            pos = 0
            for ptr, count in vec:
                count = min(count, size - pos)
                if count:
                    p.put(ptr, bytes(s.data[pos : pos + count]))
                    pos += count
            if n == 47:
                items = s.rights[0][1] if size and s.rights and s.rights[0][0] == s.received else ()
                control(
                    p,
                    msg,
                    opts,
                    items,
                    (pid, uid, gid) if s.passcred else None,
                    32 if pos < size else 0,
                )
            if not opts & 2:  # MSG_PEEK
                s.records.pop(0)
                s.consume(size)
                s.peer.tx_epoch += 1
            return size if opts & 32 else pos
        elif s.eof:
            return 0
        if flags & NONBLOCK or opts & 64:
            return -11
        t.retry = True
        return 0
    if not any(size for _, size in vec):
        return 0
    if not recv and (s.peer.eof or s.peer.closed):
        return -32
    avail = len(s.data) if recv else CAPACITY - len(s.peer.data)
    if not avail:
        if recv and s.eof:
            return 0
        if flags & NONBLOCK or opts & 64:
            return -11
        t.retry = True
        return 0
    if recv and len(s.rights) > 1:
        avail = min(avail, s.rights[1][0] - s.received)
    outgoing = bytearray()
    total = 0
    for ptr, size in vec:
        count = min(size, avail - total)
        if recv:
            p.put(ptr, bytes(s.data[total : total + count]))
        else:
            outgoing.extend(p.get(ptr, count))
        total += count
        if total == avail:
            break
    if total and not recv:
        s.peer.attach(rights)
        s.peer.data.extend(outgoing)
        s.peer.rx_epoch += 1
    if n == 47:
        items = s.rights[0][1] if s.rights and s.rights[0][0] < s.received + total else ()
        control(p, msg, opts, items)
    if recv and not opts & 2:
        if len(s.data) == CAPACITY and total:
            s.peer.tx_epoch += 1
        s.consume(total)
    return total


def ready(item, events):
    from kernel import tty

    if tty.endpoint(item[0]):
        return tty.ready(item)
    kind, state = item[:2]
    if kind == "unix":
        return state.ready()
    if kind == "pipe":
        buf, r, w = state
        if item[3]:
            return (4 if len(buf) < 65536 else 0) if r else 8
        return (1 if buf else 0) | (0 if w else 16)
    if kind == "socket":
        sockets.wait_ready(state, events)
        return pyhal.net(5, state)
    if kind == "event":
        return 4 | int(bool(state))
    if kind == "x11":
        return 4 | int(bool(state.output))
    return 5 if kind.startswith("/") else 0


def delay(t, count, ms):
    if not count and ms:
        if getattr(t, "poll_end", None) is None:
            t.poll_end = pyhal.ticks_ms() + ms if ms > 0 else 1 << 63
        if pyhal.ticks_ms() < t.poll_end:
            t.retry = True
            return 0
    t.poll_end = None
    return count


def polling(p, t, n, a, b, c, d, e, f):
    if n in (213, 291):
        flags = a if n == 291 else 0
        return descriptor(p, ["epoll", {}, flags], flags)
    if n in (232, 233, 281, 441):
        item = p.fd(a)
        if item[0] != "epoll":
            return -22
        watch = item[1]
        if n == 233:
            obj = p.fd(c)
            if obj[0] == "epoll":
                return -22
            if b in (2, 3) and c not in watch:
                return -2
            if b == 2:
                del watch[c]
                return 0
            if b == 1 and c in watch:
                return -17
            if b not in (1, 3):
                return -22
            mask, token = struct.unpack("<IQ", p.get(d, 12))
            watch[c] = [obj, mask, token, 0, 0, 0]
            return 0
        if not 1 <= c <= 0x7FFFFFFF:
            return -22
        count = 0
        for fd, reg in list(watch.items()):
            obj, mask, token, last, rx, tx = reg
            if p.fds.get(fd) is not obj:
                del watch[fd]
                continue
            if obj[0] == "unix":
                endpoint = obj[1]
                if endpoint.rx_epoch != rx:
                    last &= ~1
                if endpoint.tx_epoch != tx:
                    last &= ~4
                reg[4], reg[5] = endpoint.rx_epoch, endpoint.tx_epoch
            active = ready(obj, mask) & (mask | 24)
            flags = active & ~last if mask & (1 << 31) else active
            reg[3] = active
            if flags and mask:
                p.put(b + 12 * count, struct.pack("<IQ", flags, token))
                count += 1
                if mask & (1 << 30):
                    reg[1] = 0
                if count >= c:
                    break
        ms = (max(0, p.timeout(d) - pyhal.ticks_ms()) if d else -1) if n == 441 else signed_ms(d)
        return delay(t, count, ms)
    if n in (23, 270):
        if a > 1024:
            return -22
        size = ((a + 63) // 64) * 8
        sets = [int.from_bytes(p.get(ptr, size), "little") if ptr else 0 for ptr in (b, c, d)]
        out = [0, 0, 0]
        for fd in range(a):
            if any(bits >> fd & 1 for bits in sets):
                flags = ready(p.fd(fd), 5)
                for i, mask in enumerate((25, 12, 2)):
                    if sets[i] >> fd & 1 and flags & mask:
                        out[i] |= 1 << fd
        ms = -1
        if e:
            sec, sub = struct.unpack("<qq", p.get(e, 16))
            unit = 1000 if n == 23 else 1000000
            ms = sec * 1000 + (sub + unit - 1) // unit
        count = delay(t, sum(v.bit_count() for v in out), ms)
        if not t.retry:
            for ptr, val in zip((b, c, d), out):
                if ptr:
                    p.put(ptr, val.to_bytes(size, "little"))
        return count
    if b > 256:
        return -22
    count = 0
    for i in range(b):
        fd, events, _ = struct.unpack("<ihh", p.get(a + 8 * i, 8))
        flags = 0 if fd < 0 else 32 if fd not in p.fds else ready(p.fd(fd), events) & (events | 24)
        p.put(a + 8 * i + 6, struct.pack("<H", flags))
        count += bool(flags)
    ms = (max(0, p.timeout(c) - pyhal.ticks_ms()) if c else -1) if n == 271 else signed_ms(c)
    return delay(t, count, ms)


def signed_ms(v):
    return (v & 0xFFFFFFFF) if not v & 0x80000000 else -1
