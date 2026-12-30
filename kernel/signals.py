"""ELF signal dispositions, thread masks and process groups.

Only related guest processes may signal one another. The broker retains the
interrupted register image, including TLS and FPU state, until sigreturn.
"""

import struct
import pyhal

UNMASKABLE = (1 << 8) | (1 << 18)
DEFAULT_IGNORE = (17, 18, 23, 28)


def init(p):
    p.group = p.sid = p.pid
    p.tty = None
    p.actions = {}
    p.pending = set()
    p.child_signals = {}
    p.stopped = False
    p.alarm = 0


def fork(p, child, t):
    child.actions = p.actions.copy()
    child.pending = set()
    child.child_signals = {}
    child.alarm = 0
    child.threads[0].maskbits = t.maskbits
    child.threads[0].saved = t.saved.copy()


def reset(p):
    p.actions = {n: v for n, v in p.actions.items() if v[0] == 1}


def root(p):
    while p.parent:
        p = p.parent
    return p


def syscall(p, t, live, n, a, b, c, d):
    if n in (111, 121, 124):  # getpgrp, getpgid, getsid
        other = p if not a or n == 111 else live.get(a)
        if not other:
            return -3
        return other.sid if n == 124 else other.group
    if n == 112:
        if p.group == p.pid:
            return -1
        p.group = p.sid = p.pid
        p.tty = None
        return p.pid
    if n == 109:
        other = p if not a else live.get(a)
        if not other or (other != p and other.parent != p):
            return -3
        if other.sid != p.sid or other.sid == other.pid:
            return -1
        group = b or other.pid
        if group != other.pid and not any(
            q.group == group and q.sid == p.sid for q in live.values()
        ):
            return -1
        other.group = group
        return 0
    if n == 37:
        now = pyhal.ticks_ms()
        left = max(0, p.alarm - now)
        p.alarm = now + 1000 * a if a else 0
        return (left + 999) // 1000
    if n in (62, 200, 234):
        pid, sig = (a & 0xFFFFFFFF, b) if n != 234 else (a, c)
        if sig > 64:
            return -22
        if n in (200, 234):
            tid = a if n == 200 else b
            if n == 234 and pid != p.pid:
                return -3
            if not any(th.tid == tid for th in p.threads):
                return -3
            targets = [p]
        elif not pid or pid > 0x80000000:
            if pid == 0xFFFFFFFF:
                return -1
            group = p.group if not pid else (1 << 32) - pid
            targets = [q for q in live.values() if q.group == group and root(q) == root(p)]
        else:
            targets = [live[pid]] if pid in live and root(live[pid]) == root(p) else []
        if not targets:
            return -3
        targets = [
            q
            for q in targets
            if q.pid!=1 and (not p.uid or p.uid in (q.ruid, q.suid) or p.ruid in (q.ruid, q.suid))
        ]
        if not targets:
            return -1
        for target in targets:
            if sig == 18:
                if target.stopped and target.parent:
                    target.parent.child_states[target.pid] = 65535
                target.stopped = False
                target.pending.discard(19)
            if sig and target.actions.get(sig, (0,))[0] != 1:
                target.pending.add(sig)
        return 0
    if n == 15:
        if not t.saved:
            return -22
        t.frame, t.maskbits = t.saved.pop()
        return struct.unpack_from("<Q", t.frame, 112)[0]
    if n == 127:
        if b != 8:
            return -22
        p.put(a, struct.pack("<Q", sum(1 << (s - 1) for s in p.pending) & t.maskbits))
        return 0
    if d != 8:
        return -22
    if n == 13:
        if a in (9, 19) or not 1 <= a <= 64:
            return -22
        old = p.actions.get(a, (0, 0, 0, 0))
        new = struct.unpack("<QQQQ", p.get(b, 32)) if b else None
        if c:
            p.put(c, struct.pack("<QQQQ", *old))
        if new:
            p.actions[a] = new
            if new[0] == 1:
                p.pending.discard(a)
    else:
        mask = int.from_bytes(p.get(b, 8), "little") if b else 0
        if c:
            p.put(c, struct.pack("<Q", t.maskbits))
        if b:
            if a > 2:
                return -22
            t.maskbits = (t.maskbits | mask, t.maskbits & ~mask, mask)[a] & ~UNMASKABLE
    return 0


def deliver(p):
    if p.alarm and pyhal.ticks_ms() >= p.alarm:
        p.pending.add(14)
        p.alarm = 0
    for sig in sorted(p.pending):
        if p.stopped and sig not in (9, 18):
            continue
        bit = 1 << (sig - 1)
        t = next((x for x in p.threads if not x.maskbits & bit), None)
        if not t:
            continue
        p.pending.remove(sig)
        handler, flags, restorer, mask = p.actions.get(sig, (0, 0, 0, 0))
        if handler == 1 or (handler == 0 and sig in DEFAULT_IGNORE):
            continue
        if not handler and sig in (19, 20, 21, 22):
            p.stopped = True
            if p.parent:
                p.parent.child_states[p.pid] = (sig << 8) | 127
            continue
        if not handler or not restorer or len(t.saved) >= 16:
            if p.parent:
                p.parent.child_signals[p.pid] = sig
            p.finish(128 + sig)
            return False
        if t.wait or t.retry:
            t.put(14, -4)
            t.wait = t.deadline = 0
            t.retry = False
            t.poll_end = None
        # Keep the red zone intact and align as for a normal C call.
        sp = struct.unpack_from("<Q", t.frame, 160)[0]
        sp = ((sp - 128 - 128 - 1024) & -16) - 8
        try:
            p.put(sp, struct.pack("<QI", restorer, sig) + bytes(1148))
        except (OSError, ValueError):
            p.finish(139)
            return False
        t.saved.append((t.frame[:], t.maskbits))
        t.maskbits = (t.maskbits | mask | (0 if flags & 0x40000000 else bit)) & ~UNMASKABLE
        if flags & 0x80000000:
            p.actions.pop(sig, None)
        for i, v in ((9, sig), (10, sp + 8), (11, sp + 136), (17, handler), (20, sp)):
            t.put(i, v)
        break
    return not p.stopped
