"""Run dynamically linked x86-64 applications in PyOS user address spaces."""

import json
import struct
import pyhal
from kernel import sockets
from kernel.vfs import normalize, under

BASE = 0x400000000000
LIMIT = BASE + (256 << 20)
STACK = LIMIT - (8 << 20)
INTERP = "/lib64/ld-linux-x86-64.so.2"
EXE = "/bin/python"
MASK = (1 << 64) - 1
files = {}
dirs = {}
running = {}


def archive():
    global files
    if files:
        return
    size = int.from_bytes(pyhal.app(0, 0, 8), "little")
    if not 0 < size < 1048576:
        raise ValueError("invalid app index")
    index = json.loads(pyhal.app(0, 8, size))
    for path, (off, n) in index.items():
        files[path] = (off + size + 8, n)
        while path != "/":
            parent, leaf = path.rsplit("/", 1)
            path = parent or "/"
            dirs.setdefault(path, set()).add(leaf)


def page(n):
    return (n + 4095) & -4096


def signed(n):
    return n - (1 << 64) if n >> 63 else n


def fail(code):
    raise OSError(code, "application request")


def pack(fmt, *values):
    return struct.pack("<" + fmt, *values)


class Thread:
    def __init__(self, tid, initial=None):
        self.tid = tid
        self.frame = bytearray(initial or bytes(704))
        self.retry = False
        self.clear = self.deadline = self.wait = 0

    def put(self, index, value):
        struct.pack_into("<Q", self.frame, index * 8, value & MASK)


class Application:
    def __init__(self, c, pid, argv):
        archive()
        self.pid, self.c, self.fs, self.cwd = pid, c, c.fs, c.fs.cwd
        self.fds = {i: ["/dev/console", 0, i] for i in range(3)}
        self.interactive = not argv and getattr(c, "stdin", None) is None
        self.waiting = False
        if self.interactive:
            argv = ["-m", "pyos_console"]
        self.stdin = (getattr(c, "stdin", "") or "").encode()
        self.threads = [Thread(pid)]
        self.tid = 100000 + (pid % 30000) * 65536
        self.heap = BASE + (2 << 20)
        self.holes = []
        self.cursor = BASE + (20 << 20)
        self.loader(argv)

    def get(self, addr, n):
        if not 0 <= n <= 16 << 20:
            fail(22)
        return pyhal.app(4, self.pid, addr, n, -1) if n else b""

    def put(self, addr, data):
        if data:
            pyhal.app(4, self.pid, addr, data, -2)
        return len(data)

    def protect(self, addr, n, prot):
        return pyhal.app(4, self.pid, addr, page(n), prot & 7)

    def string(self, p):
        data = b""
        while len(data) < 4096:
            block = self.get(p, min(256, 4096 - p % 4096))
            if b"\0" in block:
                return (data + block.split(b"\0")[0]).decode()
            data += block
            p += len(block)
        fail(36)

    def path(self, ptr, base=-100):
        path = self.string(ptr)
        if not path:
            fail(2)
        folder = (
            self.cwd
            if base & 0xFFFFFFFF == 0xFFFFFF9C or path.startswith("/")
            else self.fd(base)[0]
        )
        return normalize(path, folder)

    def read(self, path, off, n):
        if path in files:
            start, total = files[path]
            if off >= total:
                return b""
            return pyhal.app(0, start + off, min(n, total - off))
        if path in ("/dev/urandom", "/dev/random"):
            return entropy(n)
        if path == "/dev/null":
            return b""
        if path == "/dev/zero":
            return bytes(n)
        if path == "/dev/console":
            return self.stdin[off : off + n]
        if under(path, "/dev"):
            fail(13)
        return self.fs.readbytes(path)[off : off + n]

    def meta(self, path):
        if path in files:
            return 0o100555, files[path][1]
        if path in dirs:
            return 0o40555, 0
        if path in ("/dev/null", "/dev/console", "/dev/zero", "/dev/urandom", "/dev/random"):
            return 0o20666, 0
        if under(path, "/dev"):
            fail(13)
        if not self.fs.exists(path):
            fail(2)
        st = self.fs.stat(path)
        return (0o40755 if st["directory"] else 0o100644), st["size"]

    def stat(self, path, p):
        mode, n = self.meta(path)
        ino = hash(path) & 0x7FFFFFFFFFFFFFFF
        data = pack("QQQIIIIQQQQ", 1, ino, 1, mode, 1000, 1000, 0, 0, n, 4096, (n + 511) // 512)
        self.put(p, data.ljust(144, b"\0"))
        return 0

    def fd(self, fd):
        if fd not in self.fds:
            fail(9)
        return self.fds[fd]

    def allocate(self, item, minimum=3):
        for i in range(minimum, 256):
            if i not in self.fds:
                self.fds[i] = item
                return i
        fail(24)

    def writable(self, path):
        if not (under(path, "/tmp") or under(path, "/home/user")) or path in files or path in dirs:
            fail(13)

    def open(self, path, flags):
        if flags & (3 | 64 | 512) and path not in ("/dev/null", "/dev/console"):
            self.writable(path)
            exists = self.fs.exists(path)
            if exists and flags & 64 and flags & 128:
                fail(17)
            if flags & 512 and exists or not exists and flags & 64:
                self.fs.writebytes(path, b"")
        mode, n = self.meta(path)
        if flags & 65536 and mode >> 12 != 4:
            fail(20)
        return self.allocate([path, n if flags & 1024 else 0, flags])

    def read_fd(self, fd, p, n, offset=None):
        f = self.fd(fd)
        if f[0] == "event":
            if not f[1]:
                fail(11)
            self.put(p, pack("Q", f[1]))
            f[1] = 0
            return 8
        data = self.read(f[0], f[1] if offset is None else offset, min(n, 1 << 20))
        self.put(p, data)
        if offset is None:
            f[1] += len(data)
        return len(data)

    def write_fd(self, fd, p, n):
        data = self.get(p, min(n, 1 << 20))
        f = self.fd(fd)
        if f[0] == "event":
            f[1] += int.from_bytes(data[:8], "little")
        elif f[0] == "/dev/console":
            pyhal.app(3, self.pid, -1, data)
        elif f[0] != "/dev/null":
            self.writable(f[0])
            if not f[2] & 3:
                fail(9)
            prev = self.fs.readbytes(f[0])
            offset = len(prev) if f[2] & 1024 else f[1]
            if offset + len(data) > 4194304:
                fail(27)
            self.fs.writebytes(
                f[0], prev[:offset].ljust(offset, b"\0") + data + prev[offset + len(data) :]
            )
            f[1] = offset + len(data)
        return len(data)

    def getdents(self, fd, p, n):
        f = self.fd(fd)
        folder = f[0]
        names = set(dirs.get(folder, ()))
        if self.fs.exists(folder):
            names.update(self.fs.listdir(folder))
        names = [".", ".."] + sorted(names)
        buf = bytearray()
        while f[1] < len(names):
            name = names[f[1]]
            path = normalize(name, folder)
            typ = 4 if self.meta(path)[0] >> 12 == 4 else 8
            name = name.encode()
            size = (len(name) + 27) & -8
            if len(buf) + size > min(n, 65536):
                break
            f[1] += 1
            buf += (pack("QQHB", f[1], f[1], size, typ) + name).ljust(size, b"\0")
        return self.put(p, bytes(buf))

    def unmap(self, addr, size):
        size = page(size)
        self.protect(addr, size, 0)
        # Recycle holes in the automatic mmap region. MAP_FIXED can replace
        # a portion of a reservation, so remove those pages from holes too.
        start, end = max(addr, BASE + (20 << 20)), min(addr + size, self.cursor)
        if end > start:
            spans = []
            for lo, hi in sorted(self.holes + [(start, end)]):
                if spans and spans[-1][1] >= lo:
                    spans[-1] = (spans[-1][0], max(hi, spans[-1][1]))
                else:
                    spans.append((lo, hi))
            self.holes = spans
        return 0

    def mmap(self, addr, size, prot, flags, fd, offset):
        n = page(size)
        if not n or n > STACK - BASE:
            fail(12)
        if not flags & 16:
            addr = next((lo for lo, hi in self.holes if hi - lo >= n), self.cursor)
        if addr < BASE or addr + n > STACK or addr % 4096:
            fail(12)
        if prot & 6 == 6:
            fail(13)
        self.cursor = max(self.cursor, addr + n)
        spans = []
        for lo, hi in self.holes:
            if lo < min(hi, addr):
                spans.append((lo, min(hi, addr)))
            if max(lo, addr + n) < hi:
                spans.append((max(lo, addr + n), hi))
        self.holes = spans
        if not prot:
            self.protect(addr, n, 0)
            return addr
        self.protect(addr, n, 3)
        pyhal.app(4, self.pid, addr, n, -3)
        if not flags & 32:
            path = self.fd(fd)[0]
            for off in range(0, n, 1 << 20):
                data = self.read(path, offset + off, min(n - off, 1 << 20))
                if not data:
                    break
                self.put(addr + off, data)
        self.protect(addr, n, prot)
        return addr

    def load(self, path, base):
        head = self.read(path, 0, 4096)
        if head[:6] != b"\x7fELF\x02\x01" or head[16:20] != b"\3\0>\0":
            fail(8)
        entry, phoff = struct.unpack_from("<QQ", head, 24)
        count = struct.unpack_from("<H", head, 56)[0]
        for i in range(count):
            kind, flags, offset, va, _, filesz, size, _ = struct.unpack_from(
                "<II6Q", head, phoff + i * 56
            )
            if kind != 1 or not size:
                continue
            a = base + (va & -4096)
            n = page(va % 4096 + size)
            if a + n > base + 1048576 or filesz > size:
                fail(8)
            self.protect(a, n, 3)
            self.put(base + va, self.read(path, offset, filesz))
            self.protect(a, n, (flags & 2) | ((flags & 1) << 2) | ((flags & 4) >> 2))
        return base + entry, base + phoff, count

    def loader(self, argv):
        entry, phdr, count = self.load(EXE, BASE)
        ld = BASE + 1048576
        pc = self.load(INTERP, ld)[0]
        self.protect(STACK, LIMIT - STACK, 3)
        sp = LIMIT

        def push(data):
            nonlocal sp
            sp -= len(data)
            self.put(sp, data)
            return sp

        env = [
            "MALLOC_ARENA_MAX=1",
            "PATH=/bin",
            "HOME=/home/user",
            "LANG=C.UTF-8",
            "LD_LIBRARY_PATH=/lib",
            "PYTHONHOME=/usr",
            "PYTHONPATH=/packages:/home/user/packages:/home/user",
            "PYTHONDONTWRITEBYTECODE=1",
            "PYTHONUNBUFFERED=1",
            "PIP_DISABLE_PIP_VERSION_CHECK=1",
            "PIP_NO_CACHE_DIR=1",
            "PIP_NO_COMPILE=1",
            "PIP_TARGET=/home/user/packages",
            "PIP_CERT=/etc/ssl/certs/ca-certificates.crt",
            "SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt",
            "QT_QPA_PLATFORM=offscreen",
            "QT_PLUGIN_PATH=/plugins",
            "QT_NO_GLIB=1",
            "QT_QPA_FONTDIR=/fonts",
            "FONTCONFIG_FILE=/etc/fonts/fonts.conf",
            "XDG_RUNTIME_DIR=/tmp",
        ]
        args = [EXE] + argv
        words = [len(args)]
        for group in (args, env):
            words.extend(push(x.encode() + b"\0") for x in group)
            words.append(0)
        words.extend(
            [
                3,
                phdr,
                4,
                56,
                5,
                count,
                6,
                4096,
                7,
                ld,
                9,
                entry,
                11,
                1000,
                12,
                1000,
                13,
                1000,
                14,
                1000,
                15,
                push(b"x86_64\0"),
                17,
                100,
                23,
                0,
                25,
                push(entropy(16)),
                31,
                words[1],
                0,
                0,
            ]
        )
        sp = (sp - 8 * len(words)) & -16
        self.put(sp, pack("Q" * len(words), *words))
        main = self.threads[0]
        main.put(17, pc)
        main.put(20, sp)
        main.put(24, 0x37F)
        main.put(27, 0x1F80)

    def submit(self, line):
        if not self.waiting:
            raise ValueError("interpreter busy")
        pyhal.app(3, self.pid, -2, b"")
        self.waiting = False
        self.stdin = line.encode()
        for th in self.threads:
            if th.wait == -2:
                th.wait = 0
                break

    def close(self):
        running.pop(self.pid, None)
        for fd in tuple(self.fds):
            self.close_fd(fd)

    def close_fd(self, fd):
        item = self.fd(fd)
        del self.fds[fd]
        if not any(other is item for other in self.fds.values()):
            sockets.close(item)

    def finish(self, code, output=b""):
        pyhal.app(3, self.pid, code & 255, output)
        self.close()

    def run(self):
        end = pyhal.ticks_ms() + 20
        for _ in range(512):
            if not self.threads or self.pid not in running:
                return
            now = pyhal.ticks_ms()
            for _ in range(len(self.threads)):
                t = self.threads.pop(0)
                self.threads.append(t)
                if not t.wait:
                    break
                if t.deadline and now >= t.deadline:
                    if not t.retry:
                        t.put(14, -110 if t.wait > 0 else 0)
                    t.wait = 0
                    break
            else:
                return
            v = 129 if t.retry else pyhal.app(2, self.pid, t.frame)
            t.retry = False
            if v is None:
                self.close()
                return
            if v == 129:
                regs = struct.unpack_from("<22Q", t.frame)
                args = [regs[i] for i in (14, 9, 10, 11, 5, 7, 6)]
                try:
                    result = self.syscall(t, *args)
                except (ValueError, OverflowError, struct.error, UnicodeError):
                    result = -22
                except OSError as e:
                    result = -(e.errno or 5)
                if t.retry and t.wait != -2:
                    t.wait = -1
                    t.deadline = pyhal.ticks_ms() + 10
                elif not t.retry:
                    t.put(14, result)
            if pyhal.ticks_ms() >= end:
                return

    def wake_op(self, first, count, second, count2, encoded):
        # FUTEX_WAKE_OP, used by Qt's semaphore when completing parallel paints.
        # The supervisor runs one syscall at a time, including the two wakes.
        op, cmp = (encoded >> 28) & 7, (encoded >> 24) & 15
        if op > 4 or cmp > 5:
            return -38
        if (first | second) & 3:
            return -22
        arg = ((encoded >> 12) & 4095 ^ 2048) - 2048
        rhs = ((encoded & 4095) ^ 2048) - 2048
        if encoded & (1 << 31):
            arg = 1 << (arg & 31)
        (old,) = struct.unpack("<i", self.get(second, 4))
        new = (arg, old + arg, old | arg, old & ~arg, old ^ arg)[op]
        self.put(second, pack("I", new & 0xFFFFFFFF))
        total = self.wake(first, count)
        if (old == rhs, old != rhs, old < rhs, old <= rhs, old > rhs, old >= rhs)[cmp]:
            total += self.wake(second, count2)
        return total

    def wake(self, addr, count, mask=0xFFFFFFFF):
        woken = 0
        for th in self.threads:
            if th.wait == addr and woken < count and getattr(th, "mask", 0xFFFFFFFF) & mask:
                th.wait = 0
                woken += 1
        return woken

    def timeout(self, addr, absolute=False, realtime=False):
        import time

        seconds, ns = struct.unpack("<qq", self.get(addr, 16))
        duration = seconds * 1000 + (ns + 999999) // 1000000
        if absolute:
            duration -= (time.time_ns() if realtime else time.monotonic_ns()) // 1000000
        return max(1, pyhal.ticks_ms() + max(0, duration))

    window = None

    def syscall(self, t, n, a, b, c, d, e, f):
        if n in (601, 602, 603) and self.window:
            return self.window.exchange(self, n, a, b, c)
        if n == 56:
            # clone with shared address space and files. clone3 falls back here.
            if a & 0x10900 != 0x10900 or not b:
                return -38
            if len(self.threads) >= 32:
                return -11
            self.tid += 1
            child = Thread(self.tid, t.frame)
            child.put(20, b)
            child.put(14, 0)
            if a & 0x80000:
                child.put(22, e)
            if a & 0x100000:
                self.put(c, pack("I", child.tid))
            if a & 0x1000000:
                self.put(d, pack("I", child.tid))
            if a & 0x200000:
                child.clear = d
            self.threads.append(child)
            return child.tid
        if n == 60 and len(self.threads) > 1:
            self.threads.remove(t)
            if t.clear:
                self.put(t.clear, bytes(4))
                self.wake(t.clear, 1)
            return 0
        if n == 202:
            op = b & 127
            if op == 5:
                return self.wake_op(a, c, e, d, f)
            if a & 3 or (op in (9, 10) and not f & 0xFFFFFFFF):
                return -22
            if op in (1, 10):
                return self.wake(a, c, f if op == 10 else 0xFFFFFFFF)
            if op not in (0, 9):
                return -38
            if int.from_bytes(self.get(a, 4), "little") != c & 0xFFFFFFFF:
                return -11
            t.deadline = self.timeout(d, op == 9, bool(b & 256)) if d else 0
            t.mask = f if op == 9 else 0xFFFFFFFF
            t.wait = a
            return 0
        if n in (35, 230):
            t.deadline = self.timeout(a if n == 35 else c, n == 230 and b & 1, a == 0)
            t.wait = -1
            return 0
        if n in (60, 231):
            self.finish(a)
            return 0
        if n in (41, 42, 44, 45, 51, 52, 54, 55, 307):
            return sockets.syscall(self, t, n, a, b, c, d, e, f)
        if n in (0, 1) and self.fd(a)[0] == "socket":
            return sockets.transfer(self, t, a, b, c, 0, n == 1)
        if n == 0 and a == 0 and self.interactive and not self.stdin:
            self.waiting = True
            t.wait = -2
            t.deadline = 0
            t.retry = True
            return 0
        if n == 0:
            result = self.read_fd(a, b, c)
            if not a and self.interactive and self.fd(0)[1] >= len(self.stdin):
                self.stdin = b""
                self.fd(0)[1] = 0
            return result
        if n == 1:
            return self.write_fd(a, b, c)
        if n in (2, 257):
            path = self.path(a) if n == 2 else self.path(b, a)
            return self.open(path, b if n == 2 else c)
        if n == 3:
            self.close_fd(a)
            return 0
        if n in (4, 6):
            return self.stat(self.path(a), b)
        if n == 5:
            return self.stat(self.fd(a)[0], b)
        if n == 262:
            path = (
                self.fd(a)[0]
                if d & 4096 and (not b or self.get(b, 1) == b"\0")
                else self.path(b, a)
            )
            return self.stat(path, c)
        if n == 8:
            item = self.fd(a)
            pos = (0, item[1], self.meta(item[0])[1])[c] + signed(b) if c < 3 else -1
            if pos < 0:
                return -22
            item[1] = pos
            return pos
        if n == 9:
            return self.mmap(a, b, c, d, e, f)
        if n == 10:
            return self.protect(a, b, c)
        if n == 11:
            return self.unmap(a, b)
        if n == 12:
            if BASE + (2 << 20) <= a < BASE + (20 << 20):
                if a > self.heap:
                    self.protect(page(self.heap), page(a) - page(self.heap), 3)
                self.heap = a
            return self.heap
        if n in (13, 14, 24, 28, 131, 273):
            return 0
        if n == 290:
            return self.allocate(["event", a, b])
        if n in (7, 271):
            if b > 256:
                fail(22)
            count = 0
            for i in range(b):
                fd, events, _ = struct.unpack("<ihh", self.get(a + 8 * i, 8))
                item = self.fds.get(fd)
                revents = 0
                if item and item[0] == "socket":
                    sockets.wait_ready(item[1], events)
                    revents = pyhal.net(5, item[1]) & (events | 8)
                if item and item[0] == "event" and item[1]:
                    revents = events & 1
                self.put(a + 8 * i + 6, pack("H", revents))
                count += int(bool(revents))
            if not count and c:
                if not getattr(t, "poll_end", 0):
                    t.poll_end = (
                        self.timeout(c)
                        if n == 271
                        else (pyhal.ticks_ms() + c if c < 0x80000000 else MASK)
                    )
                if pyhal.ticks_ms() < t.poll_end:
                    t.retry = True
                    return 0
            t.poll_end = 0
            return count
        if n == 16 and b == 0x5421:
            item = self.fd(a)
            item[2] = (item[2] & ~2048) | (2048 if any(self.get(c, 4)) else 0)
            return 0
        if n == 16:
            return -25
        if n == 17:
            return self.read_fd(a, b, c, d)
        if n in (19, 20):
            fn = self.read_fd if n == 19 else self.write_fd
            return sum(
                fn(a, *struct.unpack("<QQ", self.get(b + i * 16, 16))) for i in range(min(1024, c))
            )
        if n in (21, 269, 439):
            self.meta(self.path(a) if n == 21 else self.path(b, a))
            return 0
        if n == 39:
            return self.pid
        if n == 186:
            return t.tid
        if n == 218:
            t.clear = a
            return t.tid
        if n == 158 and a == 0x1002:
            t.put(22, b)
            return 0
        if n == 63:
            self.put(
                a,
                b"".join(
                    x.ljust(65, b"\0")
                    for x in (
                        b"PyOS",
                        b"pyos",
                        pyhal.VERSION.encode(),
                        b"PyOS " + pyhal.VERSION.encode(),
                        b"x86_64",
                        b"",
                    )
                ),
            )
            return 0
        if n == 72:
            item = self.fd(a)
            if b in (0, 1030):
                return self.allocate(item, c)
            if b == 3:
                return item[2]
            if b == 4:
                item[2] = c
            return 0
        if n in (83, 258):
            path = self.path(a) if n == 83 else self.path(b, a)
            self.writable(path)
            if self.fs.exists(path):
                return -17
            self.fs.mkdir(path)
            return 0
        if n in (84, 87, 263):
            path = self.path(a) if n != 263 else self.path(b, a)
            self.writable(path)
            if not self.fs.exists(path):
                return -2
            self.fs.remove(path, n == 84 or n == 263 and bool(c & 512))
            return 0
        if n in (82, 264):
            src, dst = (
                (self.path(a), self.path(b)) if n == 82 else (self.path(b, a), self.path(d, c))
            )
            self.writable(src)
            self.writable(dst)
            self.fs.move(src, dst)
            return 0
        if n in (74, 75):
            self.fd(a)
            self.fs.sync()
            return 0
        if n in (90, 91, 95, 268, 280):
            return 0
        if 188 <= n <= 199:
            return -95
        if n == 79:
            name = self.cwd.encode() + b"\0"
            return self.put(a, name) if len(name) <= b else -34
        if n == 80:
            path = self.path(a)
            if self.meta(path)[0] >> 12 != 4:
                return -20
            self.cwd = path
            return 0
        if n in (89, 267):
            path = self.path(a) if n == 89 else self.path(b, a)
            if path == "/proc/self/exe":
                return self.put(b if n == 89 else c, EXE.encode()[: c if n == 89 else d])
            self.meta(path)
            return -22
        if n in (102, 104, 107, 108):
            return 1000
        if n == 110:
            return 1
        if n == 217:
            return self.getdents(a, b, c)
        if n == 201:
            import time

            sec = int(time.time())
            if a:
                self.put(a, pack("Q", sec))
            return sec
        if n in (228, 229, 96):
            import time

            ns = (
                10000000
                if n == 229
                else time.time_ns()
                if not a or n == 96
                else time.monotonic_ns()
            )
            self.put(
                a if n == 96 else b, pack("QQ", ns // 10**9, ns % 10**9 // (1000 if n == 96 else 1))
            )
            return 0
        if n == 302:
            if d:
                self.put(
                    d,
                    pack(
                        "QQ",
                        *((2097152, MASK) if b == 3 else (256, 256) if b == 7 else (MASK, MASK)),
                    ),
                )
            return 0
        if n == 318:
            return self.put(a, entropy(min(b, 65536)))
        if n == 204:
            if b < 8:
                return -22
            self.put(c, pack("Q", 1))
            return 8
        return -38


def entropy(count):
    import os

    return os.urandom(count)


def poll():
    for proc in tuple(running.values()):
        try:
            proc.run()
        except Exception as err:
            import traceback

            traceback.print_exc()
            if proc.pid in running:
                proc.finish(1, ("Application error: " + str(err) + "\n").encode())


def available():
    try:
        return bool(pyhal.app(0, 0, 8))
    except OSError:
        return False


def create(argv, c):
    from kernel import processes

    if not available():
        raise ValueError("application bundle unavailable, use make image and at least 1 GiB RAM")
    pid = pyhal.app(1, "qt" if argv[:2] == ["-m", "qtbridge"] else "python3")
    try:
        running[pid] = Application(c, pid, argv)
    except BaseException:
        processes.discard(pid)
        raise
    return running[pid]


def launch(argv, c):
    from kernel import processes

    app = create(argv, c)
    return processes.foreground(app.pid, c, app.interactive)


def qt(argv, c):
    from kernel import processes

    desktop = getattr(c, "desktop", None)
    if not desktop:
        raise ValueError("start the desktop first")
    proc = create(["-m", "qtbridge"] + argv, c)
    if not desktop.launch("qt", proc=proc):
        processes.discard(proc.pid)
        raise ValueError("could not open Qt window")
    c.stdout.write("Qt PID %d\n" % proc.pid)
