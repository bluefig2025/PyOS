"""Run dynamically linked x86-64 applications in PyOS user address spaces."""

import json
import struct
import pyhal
from kernel.systemfs import permissions
from kernel import sockets, unix, shm, signals, accounts, tty, fileops
from kernel.vfs import normalize, under

BASE = 0x400000000000
LIMIT = BASE + (512 << 30)
STACK = LIMIT - (8 << 20)
INTERP = "/lib64/ld-linux-x86-64.so.2"
EXE = "/bin/python"
FREE = "/bin/python3t"
MASK = (1 << 64) - 1
files = {}
dirs = {}
running = {}
optical = None
# Counts are cumulative, timing uses 10 ms PIT samples.
dispatches = overdue = max_late = calls = passes = service_ms = max_pass = 0
ready = False
# Only the syscall number and argument registers are needed without seccomp.
_syscall_regs = struct.Struct("<40xQQQ8xQQQ16xQ")


def archive():
    global files
    if files:
        return
    size = int.from_bytes(pyhal.app(0, 0, 8), "little")
    if not 0 < size < 1048576:
        raise ValueError("invalid app index")
    index = json.loads(pyhal.app(0, 8, size))
    if pyhal.app(7):
        if not optical:
            raise OSError("ISO application volume missing")
        optical.validate(index)
    if not optical and pyhal.boot_info()[0] & 512:
        if sum(n for off,n in index.values()) != pyhal.boot_info()[3] - size - 8:
            raise ValueError("RAM archive size mismatch")
    index_files(index, None if optical else -size - 8)


def index_files(index, limit):
    end = 0
    for path, (off, n) in index.items():
        if off != end or n < 0 or normalize(path) != path:
            raise ValueError("bad index")
        end += n
    if limit is not None and limit >= 0 and limit != end:
        raise ValueError("base size mismatch")
    for path, (off, n) in index.items():
        files[path] = (off - min(limit or 0, 0), n)
        while path != "/":
            parent, leaf = path.rsplit("/", 1)
            path = parent or "/"
            dirs.setdefault(path, set()).add(leaf)

    for name in dirs.get("/bin", ()):
        files["/usr/bin/" + name] = files["/bin/" + name]
        dirs.setdefault("/usr/bin", set()).add(name)


def install_system(fs):
    if available():
        from kernel.systemfs import SystemFS

        archive()
        reader = optical.read if optical else lambda off, n: pyhal.app(0, off, n)
        if getattr(fs, "installed", False):
            from kernel.installed import BASE as base

            vol = fs.mounts["/"]
            node = vol.node(base)
            from kernel.installed import archive_reader

            reader = archive_reader(vol, node)
            fs.base_archive = reader.__self__
        # The immutable bundle includes QEMU DNS defaults. Prefer the live
        # DHCP provider only on a RAM root where it was installed.
        from drivers import virtnet
        if (virtnet.adapter and virtnet.adapter.dynamic and
                fs.mounts["/"].kind == "ramfs" and fs.exists("/etc/resolv.conf")):
            files.pop("/etc/resolv.conf", None)
        fs.install_system(SystemFS(files, dirs, reader))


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
        self.maskbits = 0
        self.saved = []
        self.no_new_privs = False
        self.filters = ()
        self.frame = bytearray(initial or bytes(704))
        self.retry = False
        self.clear = self.deadline = self.wait = 0

    def put(self, index, value):
        struct.pack_into("<Q", self.frame, index * 8, value & MASK)


class Application:
    def __init__(self, c, pid, argv, exe=EXE, user="user"):
        archive()
        self.pid, self.c, self.fs, self.cwd = pid, c, c.fs, c.fs.cwd
        accounts.init(self, user)
        self.fds = {i: ["/dev/console", 0, i] for i in range(3)}
        self.interactive = exe in (EXE, FREE) and not argv and getattr(c, "stdin", None) is None
        self.waiting = False
        if self.interactive:
            argv = ["-m", "pyos_console"]
        self.stdin = (getattr(c, "stdin", "") or "").encode()
        self.threads = [Thread(pid)]
        self.cpus = len(pyhal.cpu_info())
        self.tid = 100000 + (pid % 30000) * 65536
        self.heap = BASE + (6 << 20)
        # One cache per process family, including fork/exec helpers. Never
        # populate it from a user-controlled mapping or a mutable filesystem.
        self.netns = self.ipcns = None
        self.renderer = False
        self.image_pages = {}
        self.holes = []
        self.cursor = BASE + (20 << 20)
        self.children = set()
        self.child_groups = {}
        self.child_states = {}
        self.parent = None
        self.cloexec = set()
        signals.init(self)
        self.loader(argv, exe)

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

    def path(self, ptr, base=-100, follow=True):
        path = self.string(ptr)
        if not path:
            fail(2)
        folder = (
            self.cwd
            if base & 0xFFFFFFFF == 0xFFFFFF9C or path.startswith("/")
            else self.fd(base)[0]
        )
        if (
            not path.startswith("/")
            and base & 0xFFFFFFFF != 0xFFFFFF9C
            and (not folder.startswith("/") or self.meta(folder)[0] >> 12 != 4)
        ):
            fail(20)
        path = accounts.resolve(self, path, folder, follow)
        if path.startswith("/usr/bin/") and path[4:] in files:
            return path[4:]
        return path

    def proc_link(self, path):
        if path == "/proc/self/exe":
            return self.exe
        if path == "/proc/self/cwd":
            return self.cwd
        if path.startswith("/proc/self/fd/"):
            name = path[14:]
            if not name.isdigit() or int(name) not in self.fds:
                fail(2)
            return self.fds[int(name)][0]

    def proc_data(self, path):
        if path == "/proc/self/cmdline":
            return self.cmdline
        if path == "/proc/self/status":
            return (
                f"Name:\t{self.exe.rsplit('/', 1)[-1]}\nPid:\t{self.pid}\n"
                f"PPid:\t{self.parent.pid if self.parent else int(self.pid!=1)}\n"
                f"Uid:\t{self.ruid}\t{self.uid}\t{self.suid}\t{self.uid}\n"
                f"Gid:\t{self.rgid}\t{self.gid}\t{self.sgid}\t{self.gid}\n"
                f"Threads:\t{len(self.threads)}\nUmask:\t{self.umask:04o}\n"
            ).encode()

    def read(self, path, off, n):
        if path in ("/proc/self/status", "/proc/self/cmdline"):
            return self.proc_data(path)[off : off + n]
        if path in files:
            return self.fs.system.read(path, off, n)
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
        return self.fs.read_range(path, off, n)

    def meta(self, path):
        if path.startswith("/proc/self/"):
            target = self.proc_link(path)
            if target is not None:
                return 0o120777, len(target.encode())
            data = self.proc_data(path)
            if data is not None:
                return 0o100444, len(data)
        if path in ("/etc/passwd", "/etc/group"):
            return 0o100444, len(accounts.database(path))
        if path in ("/proc/self/task", "/proc/self/fd", "/proc/self"):
            return 0o40555, 0
        if path.startswith("/proc/self/task/") and any(
            path == "/proc/self/task/" + str(t.tid) for t in self.threads
        ):
            return 0o40555, 0
        if path in ("/dev", "/dev/pts"):
            return 0o40555, 0
        if tty.endpoint(path):
            return tty.metadata(self, path)[2], 0
        if path in files:
            return 0o100000 | permissions(path), files[path][1]
        if path in dirs and path not in ("/", "/bin", "/etc"):
            return 0o40555, 0
        if path in ("/dev/null", "/dev/console", "/dev/zero", "/dev/urandom", "/dev/random"):
            return 0o20666, 0
        if under(path, "/dev"):
            fail(13)
        if not self.fs.exists(path):
            fail(2)
        st = self.fs.stat(path)
        node = self.fs.node(path)
        if hasattr(node, "target"):
            return 0o120777, len(node.target.encode())
        mode = st["mode"]
        if under(path, "/home") and self.fs.resolve(path)[0].kind != "ramfs":
            mode = mode if path != "/home" else 0o755
        return (0o40000 if st["directory"] else 0o100000) | mode, st["size"]

    def stat(self, path, p, item=None):
        inode = item[3] if item and len(item) == 4 and path.startswith("/") else None
        mode, n = (0o100000 | inode.mode, inode.byte_size()) if inode else self.meta(path)
        ino = hash(path) & 0x7FFFFFFFFFFFFFFF
        links = 1
        node = None
        if inode or path not in files and path not in dirs and mode >> 12 in (4, 8):
            vol, name = self.fs.resolve(path)
            if vol.kind == "ext2" and self.fs.exists(path):
                node = vol.node(name)
                ino = node.ino
                links = node.links
            if vol.kind == "fat32":
                node = vol.node(name)
            if hasattr(vol, "nodes") and (inode or name in vol.nodes):
                node = inode or vol.node(name)
                ino = hash(node) & 0x7FFFFFFFFFFFFFFF
                links = sum(v is node for v in vol.nodes.values())
        if path == "/proc/self/task":
            links = 2 + len(self.threads)
        uid, gid = accounts.owner(self, path, inode)
        dev = 0
        if tty.endpoint(path):
            uid, gid, mode, dev = tty.metadata(self, path)
        data = pack("QQQIIIIQQQQ", 1, ino, links, mode, uid, gid, 0, dev, n, 4096, (n + 511) // 512)
        for key in ("atime", "mtime", "ctime"):
            data += pack("qQ", *divmod(getattr(node, key, 0), 1000000000))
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
        if path in ("/var/lib/pyos", "/var/lib/pyos/base.bin", "/var/lib/pyos/index"):
            fail(30)
        if path in files or (path in dirs and path not in ("/", "/bin", "/etc")):
            fail(30)
        if not self.uid and path == "/etc" and not self.fs.mounts["/"].ro:
            return
        if not self.uid and any(
            under(path, base)
            for base in ("/etc", "/run", "/var", "/opt", "/sbin", "/home", "/users", "/root")
        ):
            return self.fs.writable(path)
        if not (
            under(path, "/tmp")
            or under(path, "/users")
            and path != "/users"
            or under(path, "/home/user")
        ):
            fail(13)

    def open(self, path, flags, mode=0o666):
        if tty.endpoint(path):
            return tty.open_device(self, path, flags)
        created = False
        if flags & 0x200000:
            flags &= 0x200000 | 65536 | 131072 | 524288
        if flags & 64:
            if self.fs.exists(path):
                if flags & 128:
                    fail(17)
            else:
                self.writable(path)
                accounts.parent(self, path)
                self.fs.writebytes(path, b"")
                accounts.created(self, path, mode)
                created = True
        mode, n = self.meta(path)
        if flags & 131072 and mode >> 12 == 10 and not flags & 0x200000:
            fail(40)
        if not created and not flags & 0x200000:
            if mode >> 12 == 4 and flags & (3 | 512):
                fail(21)
            accounts.check(self, path, (4, 2, 6, 6)[flags & 3] | (2 if flags & 512 else 0))
            if flags & 512 and mode >> 12 == 8:
                self.fs.writebytes(path, b"")
                fileops.touch(self.fs.node(path))
                n = 0
        if flags & 65536 and mode >> 12 != 4:
            fail(20)
        item = [path, n if flags & 1024 else 0, flags]
        # Keep the open RAM inode alive across unlink/rename and path reuse.
        if (
            mode >> 12 == 8
            and path not in files
            and (
                under(path, "/run")
                or under(path, "/tmp")
                or under(path, "/home/user")
                or under(path, "/users")
            )
        ):
            vol, name = self.fs.resolve(path)
            if vol.kind == "ramfs":
                item.append(vol.node(name))
        return self.allocate(item)

    def contents(self, item):
        if len(item) == 4 and item[0].startswith("/"):
            data = item[3].data
            return data if isinstance(data, bytes) else data.encode()
        return self.fs.readbytes(item[0])

    def replace(self, item, data):
        self.writable(item[0])
        if len(item) == 4 and item[0].startswith("/"):
            item[3].data = bytes(data)
            fileops.touch(item[3])
        else:
            self.fs.writebytes(item[0], data)

    def read_fd(self, fd, p, n, offset=None):
        f = self.fd(fd)
        if f[0] == "event":
            if not f[1]:
                fail(11)
            self.put(p, pack("Q", f[1]))
            f[1] = 0
            return 8
        pos = f[1] if offset is None else offset
        if f[2] & 0x200000 or f[2] & 3 == 1 and f[0] != "/dev/console":
            fail(9)
        if len(f) == 4 and f[0].startswith("/"):
            data = self.contents(f)[pos : pos + min(n, 1 << 20)]
        else:
            data = self.read(f[0], pos, min(n, 1 << 20))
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
            p = self
            while p.parent:
                p = p.parent
            pyhal.app(3, p.pid, -1, data)
        elif f[0] != "/dev/null":
            self.writable(f[0])
            if f[2] & 0x200000 or not f[2] & 3:
                fail(9)
            vol, name = self.fs.writable(f[0])
            if vol.kind == "ext2":
                offset = vol.node(name).size if f[2] & 1024 else f[1]
                vol.write_range(name, offset, data)
                f[1] = offset + len(data)
                return len(data)
            prev = self.contents(f)
            offset = len(prev) if f[2] & 1024 else f[1]
            if offset + len(data) > 4194304:
                fail(27)
            self.replace(f, prev[:offset].ljust(offset, b"\0") + data + prev[offset + len(data) :])
            f[1] = offset + len(data)
        return len(data)

    def getdents(self, fd, p, n):
        f = self.fd(fd)
        folder = f[0]
        if f[2] & 0x200000:
            fail(9)
        if self.meta(folder)[0] >> 12 != 4:
            fail(20)
        names = set()
        if folder == "/dev":
            names.update(("ptmx", "pts", "tty", "null", "urandom", "zero", "random", "console"))
        if folder == "/dev/pts":
            names.update(k.split("/")[-1] for k in tty.pairs)
        if folder == "/proc":
            names.add("self")
        if folder == "/proc/self":
            names.update(("fd", "task", "cmdline", "status", "cwd", "exe"))
        if folder == "/proc/self/task":
            names.update(str(t.tid) for t in self.threads)
        if folder == "/proc/self/fd":
            names.update(map(str, self.fds))
        if self.fs.exists(folder) and folder != "/dev":
            names.update(self.fs.listdir(folder))
        names = [".", ".."] + sorted(names)
        buf = bytearray()
        while f[1] < len(names):
            name = names[f[1]]
            path = normalize(name, folder)
            try:
                typ = (
                    10 if folder == "/proc/self/fd" and name.isdigit() else self.meta(path)[0] >> 12
                )
            except OSError:
                typ = 0
            name = name.encode()
            size = (len(name) + 27) & -8
            if len(buf) + size > min(n, 65536):
                if not buf:
                    fail(22)
                break
            f[1] += 1
            buf += (pack("QQHB", f[1], f[1], size, typ) + name).ljust(size, b"\0")
        return self.put(p, bytes(buf))

    def unmap(self, addr, size):
        size = page(size)
        pyhal.app(4, self.pid, addr, size, -4)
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

    def map_archive(self, path, addr, n, offset, prot):
        chunk = 1 << 20
        total = files[path][1]
        while n:
            start = offset & -chunk
            skip = offset - start
            count = min(n, chunk - skip)
            key = path, start
            backing = self.image_pages.get(key)
            if backing is None:
                data = self.read(path, start, min(chunk, total - start))
                if len(data) != min(chunk, total - start):
                    fail(5)
                backing = self.image_pages[key] = pyhal.app(12, data)
            pyhal.app(15, backing, self.pid, addr, count, skip, prot | 16)
            n -= count
            offset += count
            addr += count

    def mmap(self, addr, size, prot, flags, fd, offset):
        n = page(size)
        if not n or n > STACK - BASE:
            fail(12)
        if not flags & 16:
            addr = next((lo for lo, hi in self.holes if hi - lo >= n), self.cursor)
        if addr < BASE or addr + n > shm.BASE or addr % 4096:
            fail(12)
        if prot & 6 == 6:
            fail(13)
        if not flags & 32:
            item = self.fd(fd)
            path = item[0]
            if offset % 4096:
                return -22
            if item[2] & 3 == 1 or item[2] & 0x200000:
                return -13
            if not path.startswith("/") or tty.endpoint(path):
                return -19
        self.cursor = max(self.cursor, addr + n)
        spans = []
        for lo, hi in self.holes:
            if lo < min(hi, addr):
                spans.append((lo, min(hi, addr)))
            if max(lo, addr + n) < hi:
                spans.append((max(lo, addr + n), hi))
        self.holes = spans
        if flags & 1 and not flags & 32:
            if len(item) == 4:
                writable = (item[2] & 3) == 2
                if prot & 4 or prot & 2 and not writable:
                    return -13
                pyhal.app(
                    15,
                    item[3].shared_pages(),
                    self.pid,
                    addr,
                    n,
                    offset,
                    prot | (8 if writable else 0),
                )
                return addr
            if prot & 2:
                return -19
        if flags & 16:
            pyhal.app(4, self.pid, addr, n, -4)
        if not prot:
            self.protect(addr, n, 0)
            return addr
        if (
            not flags & 32
            and not prot & 2
            and path.startswith("/lib/")
            and path in files
            and files[path][1] >= 8 << 20
            and offset + n <= page(files[path][1])
        ):
            self.map_archive(path, addr, n, offset, prot)
            return addr
        self.protect(addr, n, 3)
        pyhal.app(4, self.pid, addr, n, -3)
        if not flags & 32:
            for off in range(0, n, 1 << 20):
                data = (
                    self.contents(item)[offset + off : offset + min(n, off + (1 << 20))]
                    if len(item) == 4
                    else self.read(path, offset + off, min(n - off, 1 << 20))
                )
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
            if a + n > base + (4 << 20) or filesz > size:
                fail(8)
            self.protect(a, n, 3)
            self.put(base + va, self.read(path, offset, filesz))
            self.protect(a, n, (flags & 2) | ((flags & 1) << 2) | ((flags & 4) >> 2))
        return base + entry, base + phoff, count

    def loader(self, argv, exe=EXE, envp=None):
        self.exe = exe
        entry, phdr, count = self.load(exe, BASE)
        ld = BASE + (4 << 20)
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
            "DISPLAY=:1" if any(p.exe == "/bin/Xvfb" for p in running.values()) else "DISPLAY=:0",
            "MIMALLOC_ARENA_RESERVE=32768",
            "MIMALLOC_ALLOW_LARGE_OS_PAGES=0",
            "HOME=/home/user",
            "LANG=C.UTF-8",
            "LD_LIBRARY_PATH=/lib",
            "PYTHONHOME=/usr",
            "PYTHONSAFEPATH=1" if argv[:2] == ["-m", "qtbridge"] else "PYTHONSAFEPATH=",
            (
                "PYTHONPATH=/packages"
                if argv[:3] == ["-m", "qtbridge", "--builtin"]
                else "PYTHONPATH=/packages:/home/user/packages:/home/user"
            ),
            "PYTHONDONTWRITEBYTECODE=1",
            "PYTHONUNBUFFERED=1",
            "PIP_DISABLE_PIP_VERSION_CHECK=1",
            "PIP_NO_CACHE_DIR=1",
            "PIP_ONLY_BINARY=:all:",
            "PIP_PLATFORM="
            + " ".join("manylinux_2_%d_x86_64" % i for i in range(41, 16, -1))
            + " manylinux2014_x86_64 linux_x86_64",
            "PIP_NO_COMPILE=1",
            "PIP_TARGET=/home/user/packages",
            "PIP_CERT=/etc/ssl/certs/ca-certificates.crt",
            "SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt",
            "LIBGL_DRIVERS_PATH=/lib/dri",
            "GALLIUM_DRIVER=softpipe",
            "LIBGL_ALWAYS_SOFTWARE=1",
            "MESA_SHADER_CACHE_DISABLE=true",
            "QT_QPA_PLATFORM=offscreen",
            "QT_PLUGIN_PATH=/plugins",
            "QT_NO_GLIB=1",
            "QT_QPA_FONTDIR=/fonts",
            "FONTCONFIG_FILE=/etc/fonts/fonts.conf",
            "XDG_RUNTIME_DIR=/tmp",
        ]
        if self.fs.exists("/etc/timezone"):
            env.append("TZ=" + self.fs.read("/etc/timezone").strip())
        env = [v.replace("/home/user", self.home) for v in env]
        env += ["USER=" + self.user, "LOGNAME=" + self.user, "SHELL=/bin/sh", "TERM=dumb"]
        if getattr(getattr(self.c, "desktop", None), "x11", False):
            env = [v for v in env if not v.startswith(("DISPLAY=", "QT_QPA_PLATFORM="))]
            env += ["DISPLAY=:0", "QT_QPA_PLATFORM=xcb", "QT_XCB_NO_MITSHM=1"]
            if argv[:2] == ["-m", "xapp"]:
                env = [v for v in env if not v.startswith(("PYTHONPATH=", "PYTHONSAFEPATH="))]
                env += ["PYTHONPATH=/packages", "PYTHONSAFEPATH=1"]
        if not self.uid:
            env = [s for s in env if not s.startswith(("PYTHONPATH=", "PYTHONSAFEPATH="))]
            env += ["PYTHONPATH=/packages", "PYTHONSAFEPATH=1"]
        env = [s if not s.startswith("PATH=") else "PATH=/bin:/opt/bin" for s in env]
        if envp is not None:
            env = envp
        if exe == FREE:
            env = [v for v in env if not v.startswith(("PYTHONPATH=", "PIP_TARGET="))]
            env += [
                f"PYTHONPATH=/packages:{self.home}/packages-t:{self.home}",
                f"PIP_TARGET={self.home}/packages-t",
            ]
        args = [exe] + argv if envp is None else argv
        self.cmdline = b"".join(x.encode() + b"\0" for x in args)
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
                self.ruid,
                12,
                self.uid,
                13,
                self.rgid,
                14,
                self.gid,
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

    def unshare(self, flags):
        if flags & 0x40000000:  # CLONE_NEWNET starts with no external adapters
            self.netns = object()
        if flags & 0x08000000:  # CLONE_NEWIPC
            self.ipcns = object()
        return 0

    def fork(self, t, stack, namespaces=0):
        from kernel import processes

        child = object.__new__(Application)
        child.__dict__.update(self.__dict__)
        # WebEngine zygote children keep their inherited broker channels.
        # Direct network access and ambient IPC names are private from birth.
        if self.exe == "/bin/QtWebEngineProcess":
            namespaces |= 0x48000000
            child.renderer = True
        child.unshare(namespaces)
        child.fds = self.fds.copy()
        child.cloexec = self.cloexec.copy()
        child.holes = self.holes.copy()
        child.interactive = False
        child.__dict__.pop("windows", None)
        child.__dict__.pop("xservice", None)
        child.detached = False
        child.busy = False
        child.parent = self
        child.children = set()
        child.child_groups = {}
        child.child_states = {}
        pid = child.pid = pyhal.app(1, "child")
        try:
            pyhal.app(5, pid, self.pid)
            child.tid = 100000 + (pid % 30000) * 65536
            child.threads = [Thread(pid, t.frame)]
            child.threads[0].no_new_privs = t.no_new_privs
            child.threads[0].filters = t.filters
            child.threads[0].put(14, 0)
            if stack:
                child.threads[0].put(20, stack)
            self.children.add(pid)
            signals.fork(self, child, t)
            shm.inherit(self.pid, pid)
            running[pid] = child
            return pid
        except BaseException:
            processes.discard(pid)
            raise

    def strings(self, ptr):
        values = []
        if not ptr:
            return values
        for i in range(1024):
            p = int.from_bytes(self.get(ptr + 8 * i, 8), "little")
            if not p:
                return values
            values.append(self.string(p))
        fail(7)

    def process_call(self, t, n, a, b, c, d):
        from kernel import processes

        if n == 59:
            if (
                hasattr(self, "windows")
                or hasattr(self, "xservice")
                or self is getattr(getattr(self.c, "desktop", None), "server", None)
            ):
                return -95
            path = self.path(a)
            if path.startswith("/usr/bin/") and path[4:] in files:
                path = path[4:]
            accounts.check(self, path, 1)
            prefix = self.read(path, 0, 14)
            script = prefix.startswith(b"#!/bin/python\n")
            if not script and prefix[:4] != b"\x7fELF":
                return -8
            argv, env = self.strings(b), self.strings(c)
            if not argv:
                argv = [path]
            if script:
                accounts.check(self, path, 4)
                argv = [EXE, path] + argv[1:]
                path = EXE
            if sum(len(x) for x in argv + env) > 131072:
                return -7
            pyhal.app(5, self.pid, 0)
            shm.release(self.pid)
            for fd in tuple(self.cloexec):
                self.close_fd(fd)
            signals.reset(self)
            self.threads = [Thread(self.pid)]
            self.threads[0].no_new_privs = t.no_new_privs
            self.threads[0].filters = t.filters
            self.threads[0].maskbits = t.maskbits
            self.heap = BASE + (6 << 20)
            self.cursor = BASE + (20 << 20)
            self.holes = []
            try:
                self.loader(argv, path, env)
            except Exception:
                self.finish(126)
            return 0
        if n == 61:
            any_child = False
            for pid in tuple(self.children):
                which = a & 0xFFFFFFFF
                group = running[pid].group if pid in running else self.child_groups.get(pid)
                if which == 0 and group != self.group:
                    continue
                if 0 < which < 0x80000000 and which != pid:
                    continue
                if 0x80000000 <= which < 0xFFFFFFFF and group != 0x100000000 - which:
                    continue
                any_child = True
                state = self.child_states.get(pid)
                if state and c & (8 if state == 65535 else 2):
                    if b:
                        self.put(b, pack("I", state))
                    self.child_states.pop(pid, None)
                    return pid
                p = processes.status(pid)
                if p[2] in processes.DONE:
                    if b:
                        self.put(
                            b,
                            pack(
                                "I",
                                self.child_signals.get(pid, p[5] << 8 if p[2] == "exited" else 9),
                            ),
                        )
                    if d:
                        self.put(d, bytes(144))
                    self.child_groups.pop(pid, None)
                    self.child_states.pop(pid, None)
                    self.child_signals.pop(pid, None)
                    self.children.remove(pid)
                    processes.reap(pid)
                    return pid
            if not any_child:
                return -10
            t.retry = not c & 1
            return 0
        if n in (22, 293):
            flags = b if n == 293 else 0
            pipe = [bytearray(), True, True]
            r = self.allocate(["pipe", pipe, flags & 2048, 0])
            try:
                w = self.allocate(["pipe", pipe, (flags & 2048) | 1, 1])
                self.put(a, pack("II", r, w))
            except Exception:
                self.close_fd(r)
                if "w" in locals():
                    self.close_fd(w)
                raise
            if flags & 524288:
                self.cloexec.update((r, w))
            return 0
        if n == 436:
            for fd in tuple(self.fds):
                if a <= fd <= b:
                    if c & 4:
                        self.cloexec.add(fd)
                    else:
                        self.close_fd(fd)
            return 0
        item = self.fd(a)
        if n == 32:
            return self.allocate(item)
        if b >= 256:
            return -9
        if a == b:
            return b if n == 33 else -22
        if b in self.fds:
            self.close_fd(b)
        self.fds[b] = item
        if n == 292 and c & 524288:
            self.cloexec.add(b)
        return b

    def pipe_io(self, t, op, fd, addr, size):
        item = self.fd(fd)
        buf, reader, writer = item[1]
        if op != item[3]:
            return -9
        if not size:
            return 0
        if op:
            if not reader:
                self.pending.add(13)
                return -32
            if len(buf) + min(size, 4096) <= 65536:
                data = self.get(addr, min(size, 65536 - len(buf)))
                buf.extend(data)
                return len(data)
        elif buf or not writer:
            n = self.put(addr, bytes(buf[:size]))
            del buf[:n]
            return n
        if item[2] & 2048:
            return -11
        t.retry = True
        return 0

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
        from kernel import processes

        self.image_pages = {}
        running.pop(self.pid, None)
        if self.parent and not getattr(self.parent, "closing", False):
            self.parent.child_groups[self.pid] = self.group
            if self.parent.actions.get(17, (0,))[0] > 1:
                self.parent.pending.add(17)
        shm.release(self.pid, True)
        self.closing = True
        # An X server is owned by its session. Closing the display tears
        # down the X server tree, even when PID 1 could adopt it.
        session = self.exe == "/bin/xsession" or getattr(self, "end_session", False)
        init = running.get(1) if not session else None
        for child in tuple(self.children):
            if init and not getattr(init, "closing", False):
                if child in running:
                    running[child].parent = init
                init.children.add(child)
                if child in self.child_signals:
                    init.child_signals[child] = self.child_signals[child]
            else:
                if child in running:
                    running[child].end_session = True
                processes.discard(child)
        self.children.clear()
        for fd in tuple(self.fds):
            self.close_fd(fd)
        primary = self is getattr(getattr(self.c, "desktop", None), "server", None)
        lockname = "/tmp/.X0-lock" if primary else "/tmp/.X1-lock"
        if (
            self.exe == "/bin/xsession"
            and (primary or hasattr(self, "windows"))
            and self.fs.exists(lockname)
            and accounts.owner(self, lockname)[0] == self.uid
        ):
            try:
                self.fs.remove(lockname)
            except OSError:
                pass
        if getattr(self, "detached", False):
            try:
                processes.reap(self.pid)
            except OSError:
                pass

    def close_fd(self, fd):
        item = self.fd(fd)
        self.cloexec.discard(fd)
        del self.fds[fd]
        fileops.release(self, item, running)
        self.release_description(item, self)

    @staticmethod
    def release_description(item, owner=None):
        if id(item) in unix.inflight:
            return
        if (tty.endpoint(item[0]) or item[0] in ("pipe", "socket", "x11", "unix")) and not any(
            other is item for p in [*running.values(), owner] if p for other in p.fds.values()
        ):
            if tty.endpoint(item[0]):
                return tty.close(item)
            if item[0] == "pipe":
                item[1][1 + item[3]] = False
            if item[0] in ("x11", "unix"):
                item[1].close()
            sockets.close(item)

    def finish(self, code, output=b""):
        pyhal.app(3, self.pid, code & 255, output)
        self.close()

    def run(self):
        global dispatches, overdue, max_late, calls
        end = pyhal.ticks_ms() + (10 if len(running) > 4 else 20)
        for _ in range(512):
            if not self.threads or self.pid not in running:
                return
            if (self.pending or self.alarm or self.stopped) and not signals.deliver(self):
                return
            now = pyhal.ticks_ms()
            for _ in range(len(self.threads)):
                t = self.threads.pop(0)
                self.threads.append(t)
                if not t.wait:
                    break
                if t.deadline and now >= t.deadline:
                    if now > t.deadline:
                        overdue += 1
                        max_late = max(max_late, now - t.deadline)
                    if not t.retry:
                        t.put(14, -110 if t.wait > 0 else 0)
                    t.wait = 0
                    break
            else:
                return
            group = [t]
            if not t.retry:
                for peer in self.threads:
                    if peer is t:
                        continue
                    if len(group) >= self.cpus:
                        break
                    if not peer.wait and not peer.retry:
                        group.append(peer)
                frames = t.frame if len(group) == 1 else bytearray().join(p.frame for p in group)
                dispatches += len(group)
                if pyhal.app(2, self.pid, frames) is None:
                    self.close()
                    return
                for cpu, peer in enumerate(group):
                    if len(group) > 1:
                        peer.frame[:] = frames[cpu * 704 : (cpu + 1) * 704]
                    peer.cpu = cpu
            for t in group:
                if self.pid not in running or t not in self.threads:
                    return
                v = struct.unpack_from("<Q", t.frame, 120)[0]
                t.retry = False
                if v == 129:
                    calls += 1
                    try:
                        if t.filters:
                            from kernel.sandbox import dispatch

                            regs = struct.unpack_from("<22Q", t.frame)
                            args = [regs[i] for i in (14, 9, 10, 11, 5, 7, 6)]
                            result = dispatch(self, t, regs, args)
                        else:
                            d, f, e, a, b, c, nr = _syscall_regs.unpack_from(t.frame)
                            result = self.syscall(t, nr, a, b, c, d, e, f)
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
                break
        return any(not thread.wait for thread in self.threads)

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
        if self.renderer and (n in (42, 49, 57, 58, 59, 109, 165, 166) or 600 <= n <= 610):
            return -1
        if self.renderer and n == 62 and a != self.pid:
            return -1
        if n in (165, 166):
            if self.pid != 1 or self.uid:
                return -1
            where = self.path(b if n == 165 else a)
            if not where.startswith("/mnt/"):
                return -1
            if n == 165:
                if self.string(c) != "ext2" or d not in (0, 1, 16):
                    return -22
                from kernel.ext2 import Ext2

                disk = self.fs.disks.get(self.string(a).removeprefix("/dev/"))
                if not disk or disk.table in ("GPT", "MBR", "invalid") or disk.busy():
                    return -16
                vol = Ext2(disk, bool(d & 1))
                vol.synchronous = bool(d & 16)
                self.fs.mount(where, vol)
            else:
                if b:
                    return -22
                self.fs.unmount(where)
            return 0
        if n in (102, 104, 105, 106, 107, 108, 113, 114, 115, 116, 117, 118, 119, 120):
            return accounts.identity(self, n, a, b, c)
        if 600 <= n <= 610 and getattr(getattr(self.c, "desktop", None), "x11", False):
            return self.c.desktop.exchange(self, n, a, b, c, d, e, f)
        if n in (0, 1, 8, 16, 17, 18, 19, 20) and a in self.fds and tty.endpoint(self.fd(a)[0]):
            item = self.fd(a)
            if n in (8, 17, 18):
                return -29
            if n == 16 and b != 0x5421:
                return tty.ioctl(self, item, b, c)
            if n in (0, 1):
                return tty.io(self, t, item, n == 0, b, c)
            if n in (19, 20):
                total = 0
                for i in range(min(c, 1024)):
                    ptr, length = struct.unpack("<QQ", self.get(b + i * 16, 16))
                    result = tty.io(self, t, item, n == 19, ptr, length)
                    if total and (t.retry or result < 0):
                        t.retry = False
                        break
                    if result < 0:
                        return result
                    total += result
                    if result < length:
                        break
                return total
        if n in (13, 14, 15, 37, 62, 109, 111, 112, 121, 124, 127, 200, 234):
            return signals.syscall(self, t, running, n, a, b, c, d)
        if n in (29, 30, 31, 67):
            return shm.syscall(self, n, a, b, c)
        if n == 606 and self.exe == "/bin/xsession" and hasattr(self, "windows"):
            win = self.windows[1]
            data = pack("ii", win.w, win.h - 38) + b"".join(pack("iiii", *ev) for ev in win.events)
            if len(data) > b:
                return -22
            self.put(a, data)
            count = len(win.events)
            win.events.clear()
            return count
        if 600 <= n <= 605 and hasattr(self, "windows"):
            from desktop.qt import exchange

            return exchange(self, n, a, b, c, d)
        if n == 53 or n == 41 and a == 1:
            return unix.create(self, n, a, b, c, d)
        if (
            n in (0, 1, 19, 20, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 54, 55, 288)
            and a in self.fds
            and self.fd(a)[0] == "unix"
        ):
            return unix.syscall(self, t, n, a, b, c, d, e, f)
        if (
            n in (0, 1, 19, 20, 42, 44, 45, 46, 47, 51, 52, 54, 55)
            and a in self.fds
            and self.fd(a)[0] == "x11"
        ):
            from desktop.x11 import transfer

            return transfer(self, t, n, a, b, c, d)
        if n in (125, 126, 157, 317):
            from kernel import sandbox

            if n in (125, 126):
                return sandbox.capabilities(self, t, n, a, b)
            if n == 157:
                return sandbox.prctl(self, t, a, b, c, d, e)
            return sandbox.seccomp(self, t, a, b, c)
        # Never turn a request for Linux namespaces into an unisolated fork.
        if n == 272:
            if a & ~0x48000000 or len(self.threads) != 1:
                return -22
            return self.unshare(a)
        if n == 56 and a & 0x7E020080 and (a & 0x36020080 or a & 0x10000):
            return -22
        if n in (57, 58) or n == 56 and not a & 0x10000:
            if self.renderer:
                return -1
            return self.fork(t, b if n == 56 else 0, a & 0x48000000 if n == 56 else 0)
        if n in (59, 61, 22, 293, 32, 33, 292, 436):
            return self.process_call(t, n, a, b, c, d)
        if n in (19, 20) and self.fd(a)[0] == "pipe":
            total = 0
            for i in range(min(c, 1024)):
                ptr, length = struct.unpack("<QQ", self.get(b + i * 16, 16))
                result = self.pipe_io(t, n - 19, a, ptr, length)
                if total and (result < 0 or t.retry):
                    t.retry = False
                    break
                if result < 0:
                    return result
                total += result
                if result < length:
                    break
            return total
        if n in (0, 1) and self.fd(a)[0] == "pipe":
            return self.pipe_io(t, n, a, b, c)
        if n == 56:
            # clone with shared address space and files. clone3 falls back here.
            if a & 0x10900 != 0x10900 or not b:
                return -38
            if len(self.threads) >= 32:
                return -11
            self.tid += 1
            child = Thread(self.tid, t.frame)
            child.no_new_privs = t.no_new_privs
            child.filters = t.filters
            child.maskbits = t.maskbits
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
        if n == 41 and self.netns is not None and a in (2, 10):
            return -100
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
        if n == 85:
            return self.open(self.path(a), 577, b)
        if n in (2, 257):
            flags = b if n == 2 else c
            follow = not (flags & 131072 or flags & 192 == 192)
            path = self.path(a, follow=follow) if n == 2 else self.path(b, a, follow)
            fd = self.open(path, flags, c if n == 2 else d)
            if flags & 524288:
                self.cloexec.add(fd)
            return fd
        if n == 3:
            self.close_fd(a)
            return 0
        if (
            n == 262
            and a & 0xFFFFFFFF == 0xFFFFFF9C
            and d & 4096
            and (not b or not any(self.get(b, 1)))
        ):
            return self.stat(self.cwd, c)
        if n == 262 and b and not d & 256 and a in self.fds and self.fd(a)[0] == "/proc/self/fd":
            name = self.string(b)
            if name.isdecimal():
                if len(name) > 3 or int(name) not in self.fds:
                    return -2
                n, a, b = 5, int(name), c
        if n in (4, 6):
            return self.stat(self.path(a, follow=n == 4), b)
        if (n == 5 or n == 262 and d & 4096 and (not b or not any(self.get(b, 1)))) and self.fd(a)[
            0
        ] in ("pipe", "socket", "event", "x11", "unix", "epoll"):
            self.put(
                b if n == 5 else c,
                pack(
                    "QQQIIII",
                    1,
                    a + 1,
                    1,
                    0o10600 if self.fd(a)[0] == "pipe" else 0o140600,
                    self.uid,
                    self.gid,
                    0,
                ).ljust(144, b"\0"),
            )
            return 0
        if n == 5:
            return self.stat(self.fd(a)[0], b, self.fd(a))
        if n == 262:
            path = (
                self.fd(a)[0]
                if d & 4096 and (not b or self.get(b, 1) == b"\0")
                else self.path(b, a, not d & 256)
            )
            return self.stat(
                path, c, self.fd(a) if d & 4096 and (not b or not any(self.get(b, 1))) else None
            )
        if n == 8:
            item = self.fd(a)
            if not item[0].startswith("/"):
                return -29
            length = len(self.contents(item)) if len(item) == 4 else self.meta(item[0])[1]
            pos = (0, item[1], length)[c] + signed(b) if c < 3 else -1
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
            if BASE + (6 << 20) <= a < BASE + (20 << 20):
                old, new = page(self.heap), page(a)
                if new < old:
                    # Return complete pages only. The allocator assumes newly
                    # acquired brk pages are zero-filled even after a trim.
                    pyhal.app(4, self.pid, new, old - new, -4)
                elif new > old:
                    try:
                        self.protect(old, new - old, 3)
                    except OSError:
                        # A failed brk returns the unchanged program break.
                        pyhal.app(4, self.pid, old, new - old, -4)
                        return self.heap
                self.heap = a
            return self.heap
        if n in (24, 28, 131, 273):
            return 0
        if n == 290:
            return unix.descriptor(self, ["event", a, b], b)
        if n in (7, 23, 213, 232, 233, 270, 271, 281, 291, 441):
            return unix.polling(self, t, n, a, b, c, d, e, f)
        if n == 16 and b == 0x541B:
            item = self.fd(a)
            if item[0] == "unix":
                return self.put(c, pack("I", len(item[1].data))) - 4
            if item[0] == "pipe":
                return self.put(c, pack("I", len(item[1][0]))) - 4
        if n == 16 and b == 0x5421:
            item = self.fd(a)
            item[2] = (item[2] & ~2048) | (2048 if any(self.get(c, 4)) else 0)
            return 0
        if n == 16:
            return -25
        if n == 285:  # fallocate, ordinary allocation on RAM files
            if b or not d or (c | d) >> 63:
                return -95 if b else -22
            item = self.fd(a)
            if item[2] & 0x200000 or not item[2] & 3:
                return -9
            if not item[0].startswith("/") or len(item) != 4:
                return -95
            if c + d > 16 << 20:
                return -27
            if item[3].byte_size() >= c + d:
                return 0
            data = self.contents(item)
            if c + d > len(data):
                self.replace(item, data.ljust(c + d, b"\0"))
            return 0
        if n in (76, 77):
            path = self.path(a) if n == 76 else self.fd(a)[0]
            if n == 77 and (not self.fd(a)[2] & 3 or self.fd(a)[2] & 0x200000):
                return -22
            self.writable(path)
            if n == 76:
                accounts.check(self, path, 2)
            if n == 76 and self.meta(path)[0] >> 12 != 8:
                return -21
            vol, key = self.fs.writable(path)
            if vol.kind == "ext2":
                if b >= 2**32:
                    return -27
                vol.truncate(key, b)
                return 0
            item = self.fd(a) if n == 77 else [path, 0, 0]
            if len(item) == 4 and path.startswith("/tmp/") and b and not item[3].byte_size():
                item[3].allocate_empty(b)
                fileops.touch(item[3])
                return 0
            if b > 4194304:
                return -27
            self.replace(item, self.contents(item)[:b].ljust(b, b"\0"))
            return 0
        if n == 18:
            item = self.fd(a)
            if not item[0].startswith("/"):
                return -29
            pos = item[1]
            try:
                item[1] = d
                return self.write_fd(a, b, c)
            finally:
                item[1] = pos
        if n == 17:
            return self.read_fd(a, b, c, d)
        if n in (19, 20):
            fn = self.read_fd if n == 19 else self.write_fd
            return sum(
                fn(a, *struct.unpack("<QQ", self.get(b + i * 16, 16))) for i in range(min(1024, c))
            )
        if n in (21, 269, 439):
            path = self.path(a) if n == 21 else self.path(b, a, not (n == 439 and d & 256))
            accounts.check(self, path, b if n == 21 else c, not (n == 439 and d & 512))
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
        if n == 73 or n == 72 and b in (5, 6, 7):
            return fileops.lock(self, t, a, 73 if n == 73 else b, b if n == 73 else c)
        if n in (137, 138):
            return fileops.statfs(self, self.path(a) if n == 137 else self.fd(a)[0], b)
        if n == 72:
            item = self.fd(a)
            if b in (0, 1030):
                out = self.allocate(item, c)
                if b == 1030:
                    self.cloexec.add(out)
                return out
            if b == 1:
                return int(a in self.cloexec)
            if b == 2:
                if c & 1:
                    self.cloexec.add(a)
                else:
                    self.cloexec.discard(a)
            if b == 3:
                return item[2]
            if b == 4:
                item[2] = (item[2] & ~3072) | (c & 3072)
            return 0 if b in (2, 4) else -22
        if n in (83, 258, 88, 266):
            if n in (83, 258):
                path = self.path(a, follow=False) if n == 83 else self.path(b, a, False)
            else:
                path = self.path(b, follow=False) if n == 88 else self.path(c, b, False)
            accounts.parent(self, path)
            if self.fs.exists(path):
                return -17
            if n in (83, 258):
                self.fs.mkdir(path)
                accounts.created(self, path, b if n == 83 else c)
            else:
                target = self.string(a)
                if not target:
                    return -2
                vol, key = self.fs.writable(path)
                if vol.kind == "ext2":
                    vol.symlink(target, key)
                    accounts.created(self, path, 0o777)
                    return 0
                if self.fs.resolve(path)[0].kind != "ramfs":
                    return -95
                self.fs.write(path, "")
                accounts.created(self, path, 0o777)
                self.fs.node(path).target = target
            return 0
        if n in (84, 87, 263):
            path = self.path(a, follow=False) if n != 263 else self.path(b, a, False)
            if not self.fs.exists(path):
                return -2
            accounts.parent(self, path, True)
            directory = n == 84 or n == 263 and bool(c & 512)
            if directory != self.fs.node(path).directory:
                return -20 if directory else -21
            if directory and self.fs.listdir(path):
                return -39
            self.fs.remove(path, directory)
            return 0
        if n in (86, 265, 82, 264, 316):
            src, dst = (
                (self.path(a, follow=False), self.path(b, follow=False))
                if n in (82, 86)
                else (self.path(b, a, n == 265 and bool(e & 1024)), self.path(d, c, False))
            )
            self.writable(src)
            if not self.fs.exists(src):
                return -2
            exists = self.fs.exists(dst)
            accounts.parent(self, dst, exists)
            if self.fs.resolve(src)[0] is not self.fs.resolve(dst)[0]:
                return -18
            if n in (86, 265):
                if self.uid not in (0, accounts.owner(self, src)[0]):
                    return -1
                self.fs.link(src, dst)
            else:
                if n == 316 and e & ~1:
                    return -22
                if n == 316 and e and exists:
                    return -17
                accounts.parent(self, src, True)
                self.fs.move(src, dst)
                for q in running.values():
                    if under(q.cwd, src):
                        q.cwd = dst + q.cwd[len(src) :]
                    for item in q.fds.values():
                        if under(item[0], src):
                            item[0] = dst + item[0][len(src) :]
            return 0
        if n in (74, 75):
            self.fd(a)
            self.fs.sync()
            return 0
        if n == 95:
            prev, self.umask = self.umask, a & 0o777
            return prev
        if n in (90, 91, 268, 92, 93, 94, 260, 452):
            fd = n in (91, 93)
            at = n in (268, 260, 452)
            item = self.fd(a) if fd else None
            path = (
                item[0]
                if fd
                else (
                    self.path(b, a, not (n == 260 and e & 256))
                    if at
                    else self.path(a, follow=n != 94)
                )
            )
            inode = item[3] if item and len(item) == 4 and path.startswith("/") else None
            if n in (90, 91, 268, 452):
                return accounts.change(self, path, c if at else b, node=inode)
            return accounts.change(self, path, None, c if at else b, d if at else c, inode)
        if n in (132, 235, 280):
            return fileops.times(self, n, a, b, c, d)
        if 188 <= n <= 199:
            return -95
        if n == 79:
            name = self.cwd.encode() + b"\0"
            return self.put(a, name) if len(name) <= b else -34
        if n in (80, 81):
            path = self.path(a) if n == 80 else self.fd(a)[0]
            if self.meta(path)[0] >> 12 != 4:
                return -20
            accounts.check(self, path, 1)
            self.cwd = path
            return 0
        if n in (89, 267):
            path = self.path(a, follow=False) if n == 89 else self.path(b, a, False)
            target = self.proc_link(path)
            if target is None:
                if self.meta(path)[0] >> 12 != 10:
                    return -22
                target = self.fs.node(path).target
            return self.put(b if n == 89 else c, target.encode()[: c if n == 89 else d])
        if n == 110:
            return self.parent.pid if self.parent else int(self.pid != 1)
        if n == 217:
            return self.getdents(a, b, c)
        if n == 99:
            total, free, _, _ = pyhal.memory()
            buf = bytearray(112)
            struct.pack_into("<q", buf, 0, pyhal.ticks_ms() // 1000)
            struct.pack_into("<QQ", buf, 32, total, free)
            struct.pack_into("<H", buf, 80, len(running))
            struct.pack_into("<I", buf, 104, 1)
            self.put(a, buf)
            return 0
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
                else time.time_ns() if not a or n == 96 else time.monotonic_ns()
            )
            self.put(
                a if n == 96 else b, pack("QQ", ns // 10**9, ns % 10**9 // (1000 if n == 96 else 1))
            )
            return 0
        if n == 302:
            if a and a != self.pid:
                return -3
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
        if n == 309:
            if a:
                self.put(a, pack("I", t.cpu))
            if b:
                self.put(b, pack("I", 0))
            return 0
        if n == 204:
            if b < 8:
                return -22
            self.put(c, pack("Q", (1 << self.cpus) - 1))
            return 8
        return -38


def entropy(count):
    import os

    return os.urandom(count)


def poll():
    global passes, ready, service_ms, max_pass
    start = pyhal.ticks_ms()
    again = False
    for proc in tuple(running.values()):
        if getattr(proc, "busy", False):
            continue
        try:
            proc.busy = True
            try:
                if proc.run():
                    again = True
            finally:
                proc.busy = False
        except Exception as err:
            import traceback

            traceback.print_exc()
            if proc.pid in running:
                proc.finish(1, ("Application error: " + str(err) + "\n").encode())

    ready = again
    elapsed = pyhal.ticks_ms() - start
    passes += 1
    service_ms += elapsed
    max_pass = max(max_pass, elapsed)


def available():
    try:
        return optical is not None if pyhal.app(7) else bool(pyhal.app(0, 0, 8))
    except OSError:
        return False


def create(argv, c, name=None, exe=EXE, user=None, init=False):
    from kernel import processes

    if user is None:
        # Console-launched programs join the current X session too. An
        # explicit account (including runas and services) always wins.
        user = getattr(getattr(c, "desktop", None), "app_user", "user")
    if not available():
        raise ValueError("application bundle unavailable, use make image and at least 1 GiB RAM")
    pid = pyhal.app(
        10 if init else 1, name or ("qt" if argv[:2] == ["-m", "qtbridge"] else "python3")
    )
    try:
        running[pid] = Application(c, pid, argv, exe, user)
    except BaseException:
        processes.discard(pid)
        raise
    return running[pid]


def launch(argv, c, exe=EXE):
    from kernel import processes

    app = create(argv, c, exe=exe, name=exe.split("/")[-1] if exe != EXE else None)
    return processes.foreground(app.pid, c, app.interactive)


def qt(argv, c):
    from kernel import processes

    desktop = getattr(c, "desktop", None)
    if not desktop:
        raise ValueError("start the desktop first")
    if getattr(desktop, "x11", False):
        app = desktop.launch("qt", argv=argv or ["-m", "pulse"])
        c.stdout.write("Qt PID %d\n" % app.pid)
        return
    proc = create(["-m", "qtbridge"] + argv, c)
    if not desktop.launch("qt", proc=proc):
        processes.discard(proc.pid)
        raise ValueError("could not open Qt window")
    c.stdout.write("Qt PID %d\n" % proc.pid)


def x11(argv, c):
    if not getattr(c, "desktop", None):
        raise ValueError("start the desktop first")
    app = create(argv, c, name="x11", exe="/bin/xclient")
    app.detached = True
    c.stdout.write("X11 PID %d\n" % app.pid)


def startx(argv, c):
    from kernel import processes

    desktop = getattr(c, "desktop", None)
    if not desktop:
        raise ValueError("start the desktop first")
    if getattr(desktop, "x11", False):
        args = argv or ["xclock"]
        exe = args[0] if args[0].startswith("/") else "/bin/" + args[0]
        if exe not in files:
            raise ValueError("unknown X client")
        app = desktop.launch("x11", argv=args[1:], exe=exe)
        c.stdout.write("X.Org :0 PID %d\n" % app.pid)
        return
    if any(p.exe in ("/bin/xsession", "/bin/Xvfb") for p in running.values()):
        raise ValueError("X.Org display :1 is already open")
    if not c.fs.exists("/tmp/.X11-unix"):
        c.fs.mkdir("/tmp/.X11-unix")
    app = create(argv, c, name="X11", exe="/bin/xsession")
    win = desktop.launch("qt", proc=app)
    if not win:
        processes.discard(app.pid)
        raise ValueError("could not open X11 display")
    win.app = "x11"
    win.title = "X.Org   :1"
    win.resize((desktop.w - 640) // 2, (desktop.h - 478) // 2, 640, 478)
    c.stdout.write("X.Org PID %d\n" % app.pid)
