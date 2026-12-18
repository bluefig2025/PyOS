"""IPv4 client operations for the ELF system call broker."""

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
        if a != 2 or b & 15 not in (1, 2):
            return -97
        if not virtnet.adapter or not virtnet.adapter.started:
            return -100
        s = pyhal.net(3, b & 15)
        try:
            return proc.allocate(["socket", s, b, None])
        except Exception:
            pyhal.net(4, s)
            raise
    item = proc.fd(a)
    if item[0] != "socket":
        return -88
    s = item[1]
    if n == 42:
        if item[3] is None:
            if c < 16:
                return -22
            addr = proc.get(b, 16)
            if addr[:2] != b"\x02\0":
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
                if f < 16:
                    return -22
                addr = proc.get(e, 16)
                pyhal.net(7, s, addr)
                item[3] = addr
            elif item[3] != proc.get(e, 16):
                return -95
        result = transfer(proc, t, a, b, c, d, n == 44)
        if n == 45 and e and f and item[3]:
            proc.put(e, item[3][: int.from_bytes(proc.get(f, 4), "little")])
            proc.put(f, struct.pack("<I", 16))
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
            else b"\x02\x00" + struct.pack(">H", pyhal.net(10, s)) + b"\x0a\x00\x02\x0f" + bytes(8)
        )
        if not addr:
            return -107
        proc.put(b, addr[: int.from_bytes(proc.get(c, 4), "little")])
        proc.put(c, struct.pack("<I", 16))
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
