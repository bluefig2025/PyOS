"""System V shared memory for ELF clients, including X11 MIT-SHM."""

import struct
import pyhal
from kernel.accounts import bits

BASE = 0x400000000000 + (512 << 30) - (256 << 20)
SPAN = 8 << 20
SLOTS = 16
segments = {}
sequence = 0


def drop(key):
    seg = segments[key]
    if seg.removed and not seg.attached:
        pyhal.app(6, 0, seg.slot, 0, 0)
        del segments[key]


def release(pid, exiting=False):
    for key, seg in list(segments.items()):
        if exiting and seg.creator == pid:
            seg.removed = True
        seg.attached.discard(pid)
        drop(key)


def inherit(parent, child):
    for seg in segments.values():
        if parent in seg.attached:
            seg.attached.add(child)


class Segment:
    def __init__(self, key, slot, pid, size, flags):
        self.key, self.slot, self.creator = key, slot, pid
        self.size, self.mode = size, flags & 0o777
        self.removed = False
        self.attached = set()
        self.base = BASE + SPAN * slot


def syscall(p, n, a, b, c):
    global sequence
    if n == 29:  # shmget
        if a:
            for key, seg in segments.items():
                if seg.namespace is p.ipcns and seg.key == a and not seg.removed:
                    if c & 0o3000 == 0o3000:
                        return -17
                    request = (c | c >> 3 | c >> 6) & 7
                    if request & ~bits(p, seg.uid, seg.gid, seg.mode):
                        return -13
                    return key if b <= seg.size else -22
            if not c & 0o1000:
                return -2
        if not 0 < b <= SPAN:
            return -22
        used = {s.slot for s in segments.values()}
        for i in range(SLOTS):
            if i not in used:
                pyhal.app(6, 0, i, b, 0)
                sequence += 1
                segments[sequence] = Segment(a, i, p.pid, b, c)
                segments[sequence].namespace = p.ipcns
                segments[sequence].uid, segments[sequence].gid = p.uid, p.gid
                return sequence
        return -28
    if n == 67:  # shmdt
        for key, seg in segments.items():
            if seg.base == a and p.pid in seg.attached:
                pyhal.app(6, p.pid, seg.slot, 0, 0)
                seg.attached.remove(p.pid)
                drop(key)
                return 0
        return -22
    if a not in segments or segments[a].namespace is not p.ipcns:
        return -22
    seg = segments[a]
    if n == 30:  # shmat
        readonly = bool(c & 0o10000)
        if b not in (0, seg.base) or p.pid in seg.attached or c & ~0o30000:
            return -22
        if (4 if readonly else 6) & ~bits(p, seg.uid, seg.gid, seg.mode):
            return -13
        pyhal.app(6, p.pid, seg.slot, seg.size, 1 if readonly else 3)
        seg.attached.add(p.pid)
        return seg.base
    if b == 0:  # IPC_RMID
        if p.uid not in (0, seg.uid):
            return -1
        seg.removed = True
        drop(a)
        return 0
    if b == 2:  # IPC_STAT (Linux x86-64 shmid_ds)
        if not bits(p, seg.uid, seg.gid, seg.mode) & 4:
            return -13
        p.put(
            c,
            struct.pack(
                "<6I24x4Q2IQ16x",
                seg.key & 0xFFFFFFFF,
                seg.uid,
                seg.gid,
                seg.uid,
                seg.gid,
                seg.mode,
                seg.size,
                0,
                0,
                0,
                seg.creator,
                0,
                len(seg.attached),
            ),
        )
        return 0
    return -22
