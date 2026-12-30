"""Process restrictions for ELF tasks. No positive Linux capabilities are issued."""

import struct


def capabilities(p, t, n, header, data):
    version, tid = struct.unpack("<Ii", p.get(header, 8))
    if version not in (0x19980330, 0x20071026, 0x20080522):
        p.put(header, struct.pack("<I", 0x20080522))
        return 0 if n == 125 and not data else -22
    if tid not in (0, t.tid):
        return -1 if n == 126 else -3
    if p.uid == 0 or p.ruid == 0 or p.suid == 0:
        return -95  # PyKernel root still uses UID-based checks.
    length = 12 if version == 0x19980330 else 24
    if n == 125:
        p.put(data, bytes(length))
    elif any(p.get(data, length)):
        return -1
    return 0


def prctl(p, t, op, a, b, c, d):
    if op == 21:
        return 2 if t.filters else 0
    if op == 22 and a == 2:
        return seccomp(p, t, 1, 0, b)
    if op == 15:  # PR_SET_NAME
        name = bytearray()
        for i in range(15):
            byte = p.get(a + i, 1)
            if byte == b"\0":
                break
            name.extend(byte)
        t.name = bytes(name)
        return 0
    if op == 16:
        p.put(a, getattr(t, "name", p.exe.rsplit("/", 1)[-1].encode()[:15]).ljust(16, b"\0"))
        return 0
    if op in (38, 39):
        if b or c or d or a != int(op == 38):
            return -22
        if op == 39:
            return int(t.no_new_privs)
        t.no_new_privs = True
        return 0
    if op == 3:
        return int(getattr(p, "dumpable", True))
    if op == 4 and a in (0, 1):
        p.dumpable = bool(a)
        return 0
    return -22


# Classic BPF subset used by seccomp. Only forward jumps and aligned reads
# of the immutable x86-64 seccomp_data record are accepted.
ALLOW = 0x7FFF0000
ERRNO = 0x50000
KILL = 0x80000000


def verify(program):
    if not program or program[-1][0] != 6:
        return False
    for pc, (code, jt, jf, k) in enumerate(program):
        if code == 32:
            if k > 60 or k % 4:
                return False
        elif code == 5:
            if pc + 1 + k >= len(program):
                return False
        elif code in (0x15, 0x25, 0x35, 0x45):
            if pc + 1 + max(jt, jf) >= len(program):
                return False
        elif code not in (0, 6, 0x04, 0x14, 0x44, 0x54, 0xA4):
            return False
    return True


def evaluate(program, words):
    acc = pc = 0
    while True:
        code, jt, jf, k = program[pc]
        pc += 1
        if code == 6:
            return k
        if code == 32:
            acc = words[k >> 2]
        elif code == 0:
            acc = k
        elif code == 5:
            pc += k
        elif code == 0x54:
            acc &= k
        elif code == 0x44:
            acc |= k
        elif code == 0xA4:
            acc ^= k
        elif code == 0x04:
            acc = (acc + k) & 0xFFFFFFFF
        elif code == 0x14:
            acc = (acc - k) & 0xFFFFFFFF
        else:
            cond = (
                acc == k
                if code == 0x15
                else acc > k if code == 0x25 else acc >= k if code == 0x35 else acc & k
            )
            pc += jt if cond else jf


def seccomp(p, t, op, flags, ptr):
    if op == 2 and not flags:
        action = int.from_bytes(p.get(ptr, 4), "little")
        return 0 if action in (ALLOW, ERRNO, KILL) else -95
    if op != 1 or flags & ~1:
        return -22
    if not ptr:
        return -14
    if not t.no_new_privs:
        return -13
    count, addr = struct.unpack("<H6xQ", p.get(ptr, 16))
    if not 1 <= count <= 4096:
        return -22
    if sum(len(x) + 4 for x in t.filters) + count > 32768:
        return -12
    instructions = tuple(struct.iter_unpack("<HBBI", p.get(addr, count * 8)))
    if not verify(instructions):
        return -22
    targets = p.threads if flags & 1 else [t]
    for peer in targets:
        if peer.filters != t.filters[: len(peer.filters)]:
            return peer.tid
    chain = t.filters + (instructions,)
    for peer in targets:
        peer.no_new_privs = True
        peer.filters = chain
    return 0


def dispatch(p, t, regs, args):
    values = struct.unpack(
        "<16I", struct.pack("<II7Q", args[0] & 0xFFFFFFFF, 0xC000003E, regs[17], *args[1:])
    )
    error = None
    for program in reversed(t.filters):
        result = evaluate(program, values)
        action = result & 0xFFFF0000
        if action == ALLOW:
            continue
        if action == ERRNO:
            if error is None:
                error = -min(result & 65535, 4095)
            continue
        # Unsupported actions, including unhandled traps, fail closed.
        if p.parent:
            p.parent.child_signals[p.pid] = 31
        p.finish(159)
        return -1
    return error if error is not None else p.syscall(t, *args)
