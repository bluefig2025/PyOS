"""IPv4 and IPv6 client operations for the ELF system call broker."""

import pyhal
import struct
from drivers import virtnet


def close(item):
    if item[0] == "socket":
        pyhal.net(4, item[1])


def wait_ready(s, events):
    for _ in range(16):
        virtnet.poll()
        if pyhal.net(5, s) & (events | 8):
            return True
    return False


def transfer(proc, t, fd, addr, length, flags, send):
    item = proc.fd(fd)
    if item[0] != "socket":
        return -88
    s = item[1]
    if not length:
        return 0
    if not item[3]:
        return -107
    if not wait_ready(s, 4 if send else 1):
        if item[2] & 2048 or flags & 64:
            return -11
        t.retry = True
        return 0
    if send:
        return pyhal.net(8, s, proc.get(addr, min(length, 65535)))
    return proc.put(addr, pyhal.net(9, s, min(length, 65535), flags & 2))


def syscall(proc, t, n, a, b, c, d, e, f):
    if n == 41:
        if a not in (2, 10) or b & 15 not in (1, 2):
            return -97
        if not virtnet.adapter or not virtnet.adapter.started:
            return -100
        s = pyhal.net(3, b & 15, a)
        try:
            return proc.allocate(["socket", s, b, None, a])
        except Exception:
            pyhal.net(4, s)
            raise
    item = proc.fd(a)
    if item[0] != "socket":
        return -88
    s = item[1]
    size = 28 if item[4] == 10 else 16
    if n == 42:
        # glibc reuses a UDP socket for address selection. AF_UNSPEC
        # disconnects the previous peer. Never report its stale source
        # address for an unrelated family on the following connect.
        if item[2] & 15 == 2 and c >= 2:
            family = int.from_bytes(proc.get(b, 2), "little")
            if family == 0:
                if item[3] is not None:
                    fresh = pyhal.net(3, 2, item[4])
                    pyhal.net(4, s)
                    item[1], item[3] = fresh, None
                return 0
            if family != item[4]:
                return -97
            if item[3] is not None and c >= size and proc.get(b, size) != item[3]:
                item[3] = None
        if item[3] is None:
            if c < size:
                return -22
            addr = proc.get(b, size)
            if addr[:2] != struct.pack("<H", item[4]):
                return -97
            pyhal.net(7, s, addr)
            item[3] = addr
        if not wait_ready(s, 4):
            if item[2] & 2048:
                return -115
            t.retry = True
        return -pyhal.net(6, s)
    if n in (44, 45):
        if n == 44 and e:
            if not item[3]:
                if f < size:
                    return -22
                addr = proc.get(e, size)
                pyhal.net(7, s, addr)
                item[3] = addr
            elif item[3] != proc.get(e, size):
                return -95
        result = transfer(proc, t, a, b, c, d, n == 44)
        if n == 45 and e and f and item[3]:
            proc.put(e, item[3][: int.from_bytes(proc.get(f, 4), "little")])
            proc.put(f, struct.pack("<I", size))
        return result
    if n == 307:
        for i in range(min(32, c)):
            off = b + 64 * i
            iov, num = struct.unpack("<QQ", proc.get(off + 16, 16))
            if num != 1:
                return -95
            data, size = struct.unpack("<QQ", proc.get(iov, 16))
            sent = transfer(proc, t, a, data, size, d, True)
            if sent < 0:
                return sent
            proc.put(off + 56, struct.pack("<I", sent))
        return min(32, c)
    if n in (51, 52):
        addr = (
            item[3]
            if n == 52
            else b"\x02\x00" + struct.pack(">H", pyhal.net(10, s)) + pyhal.net(11)[:4] + bytes(8)
        )
        if n == 51 and item[4] == 10:
            addr = (
                b"\x0a\0"
                + struct.pack(">H", pyhal.net(10, s))
                + bytes(4)
                + pyhal.net(12)
                + bytes(4)
            )
        if not addr:
            return -107
        proc.put(b, addr[: int.from_bytes(proc.get(c, 4), "little")])
        proc.put(c, struct.pack("<I", size))
        return 0
    if n == 54:
        if (b, c) in ((0, 11), (1, 20), (1, 21), (6, 1)):
            return 0
        return -92
    if n == 55:
        if b != 1 or c not in (3, 4):
            return -92
        proc.put(d, struct.pack("<I", pyhal.net(6, s) if c == 4 else item[2] & 15))
        proc.put(e, struct.pack("<I", 4))
        return 0
    return -38
