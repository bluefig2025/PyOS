"""Additional filesystem services for ELF processes on the boot CPU."""

import struct
import time
from kernel import accounts


def touch(node, write=True):
    if not hasattr(node, "uid"):
        return
    node.ctime = time.time_ns()
    if write:
        node.mtime = node.ctime
    if not hasattr(node, "atime"):
        node.atime = node.ctime


def times(p, n, a, b, c, d):
    path = None
    if n == 280:
        if d & ~256:
            return -22
        ptr = c
        if b:
            path = p.path(b, a, not d & 256)
        else:
            item = p.fd(a)
            path = item[0]
    else:
        path = p.path(a)
        ptr = b
    p.writable(path)
    if n == 280 and not b and len(item) == 4:
        node = item[3]
    else:
        p.meta(path)
        node = p.fs.node(path)
    if not hasattr(node, "uid"):
        return -95
    now = time.time_ns()
    values = []
    explicit = False
    for i in range(2):
        if not ptr:
            values.append(now)
            continue
        if n == 132:
            sec, ns = int.from_bytes(p.get(ptr + i * 8, 8), "little", signed=True), 0
        else:
            sec, ns = struct.unpack("<qq", p.get(ptr + i * 16, 16))
            if n == 235:
                ns *= 1000
            elif ns == 1073741822:
                values.append(None)
                continue
            elif ns == 1073741823:
                values.append(now)
                continue
        if not 0 <= ns < 1000000000:
            return -22
        explicit = True
        values.append(sec * 10**9 + ns)
    if values == [None, None]:
        return 0
    if p.uid not in (0, node.uid):
        if explicit:
            return -1
        accounts.check(p, path, 2)
    for key, v in zip(("atime", "mtime"), values):
        if v is not None:
            setattr(node, key, v)
    node.ctime = now
    accounts.remember(p, path, node)
    return 0


def statfs(p, path, ptr):
    if not path.startswith("/"):
        return -9
    p.meta(path)
    vol, _ = p.fs.resolve(path)
    total, free = vol.capacity()
    blocks, available = total // 4096, max(free, 0) // 4096
    magic = {"ext2":0xef53,"systemfs": 0x73797366, "fat32": 0x4D44, "procfs": 0x9FA0, "sysfs": 0x62656572}.get(
        vol.kind, 0x1021994
    )
    p.put(
        ptr,
        struct.pack(
            "<11Q32x",
            magic,
            4096,
            blocks,
            available,
            available,
            0,
            0,
            magic,
            255,
            4096,
            0x20 | int(vol.ro),
        ),
    )
    return 0


# POSIX record locks belong to a process, flock locks to an open description.
# Keep separate tables on the inode so hard links and renames share locks.
def lock(p, t, fd, cmd, ptr):
    item = p.fd(fd)
    if len(item) != 4 or not item[0].startswith("/"):
        return -95
    node = item[3]
    if cmd == 73:
        owner = id(item)
        locks = getattr(node, "flocks", {})
        how = ptr & ~4
        if how not in (1, 2, 8):
            return -22
        if how != 8 and any(k != owner and (how == 2 or v == 2) for k, v in locks.items()):
            if ptr & 4:
                return -11
            t.retry = True
            return 0
        if how == 8:
            locks.pop(owner, None)
        else:
            locks[owner] = how
        node.flocks = locks
        return 0
    kind, whence, start, length, _ = struct.unpack("<hh4xqqi", p.get(ptr, 28))
    if kind not in (0, 1, 2) or whence not in (0, 1, 2):
        return -22
    if cmd != 5 and (kind == 0 and item[2] & 3 == 1 or kind == 1 and not item[2] & 3):
        return -9
    start += (0, item[1], len(p.contents(item)))[whence]
    end = start + length if length else 1 << 63
    if length < 0:
        start, end = end, start
    if start < 0 or end > 1 << 63:
        return -22
    records = getattr(node, "locks", [])
    result = []
    for pid, mode, lo, hi in records:
        if hi <= start or lo >= end:
            result.append((pid, mode, lo, hi))
            continue
        if pid != p.pid:
            if kind != 2 and (mode or kind):
                if cmd == 5:
                    p.put(
                        ptr,
                        struct.pack("<hh4xqqi", mode, 0, lo, 0 if hi == 1 << 63 else hi - lo, pid),
                    )
                    return 0
                if cmd == 6:
                    return -11
                t.retry = True
                return 0
            result.append((pid, mode, lo, hi))
        else:
            if lo < start:
                result.append((pid, mode, lo, start))
            if hi > end:
                result.append((pid, mode, end, hi))
    if cmd == 5:
        p.put(ptr, struct.pack("<h", 2))
        return 0
    if kind != 2:
        result.append((p.pid, kind, start, end))
    if len(result) > 1024:
        return -37
    node.locks = result
    return 0


def release(p, item, live):
    if len(item) != 4 or not item[0].startswith("/"):
        return
    node = item[3]
    if hasattr(node, "locks"):
        node.locks = [v for v in node.locks if v[0] != p.pid]
    if getattr(node, "flocks", None) and not any(
        other is item for q in list(live.values()) + [p] for other in q.fds.values()
    ):
        node.flocks.pop(id(item), None)
