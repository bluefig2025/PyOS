"""Classic ext2. All guest VFS callbacks are serialized on the bootstrap CPU."""

import time
from kernel.binary import u, put


def require(ok, reason="corrupt ext2"):
    if not ok:
        raise OSError(5, reason)


def ceil(n, size):
    return (n + size - 1) // size


def bit(data, i):
    return data[i // 8] & (1 << (i % 8))


def backup(g):
    if g <= 1:
        return True
    for prime in (3, 5, 7):
        k = g
        while k % prime == 0:
            k //= prime
        if k == 1:
            return True
    return False


class Cache:
    def __init__(self, disk, size, count, ro):
        self.disk, self.size, self.count, self.ro = disk, size, count, ro
        self.blocks = {}
        self.dirty = set()
        self.hits = self.misses = 0
        self.limit = (2 << 20) // size
        self.pending = None

    def get(self, b):
        require(0 <= b < self.count, "ext2 block bounds")
        if self.pending is not None and b in self.pending:
            return self.pending[b]
        if b in self.blocks:
            self.hits += 1
            return self.blocks[b]
        self.misses += 1
        n = self.size // self.disk.sector
        data = self.disk.read_blocks(b * n, n)
        require(len(data) == self.size)
        self.store(b, data)
        return data

    def store(self, b, data):
        if b not in self.blocks and len(self.blocks) >= self.limit:
            first = next(iter(self.blocks))
            if first in self.dirty:
                self.flush()
            del self.blocks[first]
        self.blocks[b] = data

    def flush(self):
        if not self.dirty:
            return
        require(not self.ro)
        ordered = sorted(self.dirty)
        i = 0
        while i < len(ordered):
            j = i + 1
            while (
                j < len(ordered)
                and ordered[j] == ordered[j - 1] + 1
                and (j - i) * self.size < 65536
            ):
                j += 1
            self.disk.write_blocks(
                ordered[i] * (self.size // self.disk.sector),
                b"".join(self.blocks[k] for k in ordered[i:j]),
            )
            self.dirty.difference_update(ordered[i:j])
            i = j

    def invalidate(self):
        self.flush()
        self.blocks.clear()
        self.disk.invalidate()


class Inode:
    provider = None

    def __init__(self, fs, ino):
        self.fs, self.ino = fs, ino

    def raw(self):
        b, off = self.fs.location(self.ino)
        return self.fs.cache.get(b)[off : off + self.fs.isize]

    @property
    def directory(self):
        return u(self.raw(), 0, 2) >> 12 == 4

    @property
    def size(self):
        return u(self.raw(), 4)

    @property
    def links(self):
        return u(self.raw(), 26, 2)

    @property
    def target(self):
        if u(self.raw(), 0, 2) >> 12 != 10:
            raise AttributeError("target")
        require(0 < self.size <= 4096)
        return self.fs.data(self, 0, self.size).decode()

    def field(offset):
        def get(self):
            r = self.raw()
            if offset == 0:
                return u(r, 0, 2) & 4095
            if offset in (2, 24):
                return u(r, offset, 2) + (u(r, 120 if offset == 2 else 122, 2) << 16)
            return u(r, offset) * 10**9

        def set(self, value):
            def update():
                r = bytearray(self.raw())
                if offset == 0:
                    put(r, 0, (u(r, 0, 2) & 0xF000) | (value & 4095), 2)
                elif offset in (2, 24):
                    put(r, offset, value & 65535, 2)
                    put(r, 120 if offset == 2 else 122, value >> 16, 2)
                else:
                    put(r, offset, max(0, min(0xFFFFFFFF, value // 10**9)))
                self.fs.save(self.ino, r)

            self.fs.change(update)

        return property(get, set)

    mode, uid, gid, atime, ctime, mtime = map(field, (0, 2, 24, 8, 12, 16))


class Ext2:
    kind = "ext2"

    def __init__(self, disk, ro=True):
        self.disk = disk
        self.ro = True
        require(disk.sector in (512, 1024, 2048, 4096) and disk.capacity() >= 4096)
        s = disk.read_blocks(0, 4096 // disk.sector)[1024:2048]
        require(
            u(s, 56, 2) == 0xEF53 and u(s, 76) == 1 and u(s, 24) <= 2 and u(s, 28) == u(s, 24),
            "unsupported ext2 geometry",
        )
        require(
            u(s, 96) == 2 and not (u(s, 92) & ~0x38 or u(s, 100) & ~3), "unsupported ext2 features"
        )
        self.size = B = 1024 << u(s, 24)
        self.blocks, self.inodes, self.first = u(s, 4), u(s, 0), u(s, 20)
        self.bpg, self.ipg, self.isize = u(s, 32), u(s, 40), u(s, 88, 2)
        require(
            B >= disk.sector
            and self.first == int(B == 1024)
            and 1 < self.blocks <= disk.capacity() // B
        )
        require(
            8 <= self.bpg <= 8 * B
            and 11 <= self.ipg <= 8 * B
            and self.isize in (128, 256)
            and u(s, 84) == 11
        )
        self.groups = ceil(self.blocks - self.first, self.bpg)
        require(1 <= self.groups <= 4096 and self.groups * self.ipg == self.inodes)
        self.gdt = self.first + 1
        self.table = ceil(self.ipg * self.isize, B)
        self.cache = Cache(disk, B, self.blocks, self.ro)
        self.uuid = "%s-%s-%s-%s-%s" % tuple(
            s[i:j].hex() for i, j in ((104, 108), (108, 110), (110, 112), (112, 114), (114, 120))
        )
        self.layout = []
        for g in range(self.groups):
            desc = self.desc(g)
            base = self.first + g * self.bpg
            end = min(self.blocks, base + self.bpg)
            reserved = 0
            if not u(s, 100) & 1 or backup(g):
                reserved = 1 + ceil(32 * self.groups, B) + (u(s, 206, 2) if u(s, 92) & 16 else 0)
            bb, ib, it = (u(desc, i) for i in (0, 4, 8))
            require(
                base + reserved <= bb < ib < it and it + self.table <= end, "invalid ext2 metadata"
            )
            require(u(desc, 12, 2) <= end - it - self.table and u(desc, 14, 2) <= self.ipg)
            self.layout.append((base, end, bb, ib, it))
        require(self.inode(2).directory)
        if not ro:
            require(not disk.readonly and u(s, 58, 2) == 1, "read-only or unclean ext2")
            self.check()
            self.ro = self.cache.ro = False
        self.hints = {}
        self.paths = {}

    def desc(self, g):
        b, i = divmod(g * 32, self.size)
        return self.cache.get(self.gdt + b)[i : i + 32]

    def superblock(self):
        off = 1024 % self.size
        return self.cache.get(self.first)[off : off + 1024]

    def capacity(self):
        return self.blocks * self.size, u(self.superblock(), 12) * self.size

    def location(self, i):
        require(1 <= i <= self.inodes)
        g, j = divmod(i - 1, self.ipg)
        b, k = divmod(j * self.isize, self.size)
        return self.layout[g][4] + b, k

    def inode(self, i):
        require(i == 2 or 11 <= i <= self.inodes, "bad inode number")
        g, j = divmod(i - 1, self.ipg)
        require(bit(self.cache.get(self.layout[g][3]), j), "unallocated inode")
        node = Inode(self, i)
        r = node.raw()
        require(
            u(r, 0, 2) >> 12 in (4, 8, 10)
            and u(r, 26, 2) > 0
            and not u(r, 104)
            and not u(r, 108)
            and not u(r, 32) & ~0x1000,
            "unsupported inode",
        )
        return node

    def valid(self, b):
        require(self.first <= b < self.blocks, "invalid ext2 pointer")
        base, end, bb, _, it = self.layout[(b - self.first) // self.bpg]
        require(
            it + self.table <= b < end and bit(self.cache.get(bb), b - base),
            "bad ext2 block reference",
        )
        return b

    def indices(self, k):
        require(k >= 0)
        if k < 12:
            return [k]
        k -= 12
        n = self.size // 4
        for d in range(1, 4):
            if k < n**d:
                return [11 + d] + [(k // n**i) % n for i in reversed(range(d))]
            k -= n**d
        raise OSError(27, "file too large")

    def pointer(self, r, k):
        data, off = r, 40
        indices = self.indices(k)
        for depth, i in enumerate(indices):
            b = u(data, off + i * 4)
            if not b:
                return 0
            self.valid(b)
            if depth + 1 < len(indices):
                data, off = self.cache.get(b), 0
        return b

    def data(self, node, offset, count):
        r = node.raw()
        require(offset >= 0 and count >= 0)
        left = min(count, node.size - offset)
        if left <= 0:
            return b""
        if u(r, 0, 2) >> 12 == 10 and not u(r, 28):
            require(node.size < 60)
            return bytes(r[40 + offset : 40 + offset + left])
        out = bytearray()
        while left:
            k, start = divmod(offset, self.size)
            n = min(left, self.size - start)
            b = self.pointer(r, k)
            if (
                b
                and not start
                and left >= 2 * self.size
                and b not in self.cache.blocks
                and self.cache.pending is None
            ):
                blocks = 1
                while (
                    blocks < min(65536, left) // self.size
                    and b + blocks not in self.cache.blocks
                    and self.pointer(r, k + blocks) == b + blocks
                ):
                    blocks += 1
                n = self.size * blocks
                data = self.disk.read_blocks(
                    b * self.size // self.disk.sector, n // self.disk.sector
                )
                require(len(data) == n)
                out.extend(data)
            else:
                out.extend(self.cache.get(b)[start : start + n] if b else bytes(n))
            offset += n
            left -= n
        return bytes(out)

    def entries(self, node):
        if not node.directory:
            raise OSError(20, "not a directory")
        require(0 < node.size <= 16 << 20 and node.size % self.size == 0)
        for k in range(node.size // self.size):
            b = self.pointer(node.raw(), k)
            require(b)
            buf = self.cache.get(b)
            i = 0
            while i < self.size:
                ino, n, l = u(buf, i), u(buf, i + 4, 2), buf[i + 6]
                require(8 + l <= n <= self.size - i and not n % 4, "invalid ext2 dirent")
                name = bytes(buf[i + 8 : i + 8 + l]).decode("utf8", "surrogateescape")
                if ino:
                    require(ino <= self.inodes and name and "/" not in name and "\0" not in name)
                yield b, i, n, ino, name
                i += n

    def lookup(self, parent, name):
        for b, i, n, ino, key in self.entries(parent):
            if ino and key == name:
                return self.inode(ino)
        raise OSError(2, "no such file: " + name)

    def node(self, path):
        if self.cache.pending is None and path in self.paths:
            return self.paths[path]
        node = self.inode(2)
        for name in path.split("/"):
            if name:
                require(name not in (".", ".."))
                node = self.lookup(node, name)
        if self.cache.pending is None:
            if len(self.paths) > 256:
                self.paths.clear()
            self.paths[path] = node
        return node

    def listdir(self, path):
        return sorted(
            name
            for _, _, _, ino, name in self.entries(self.node(path))
            if ino and name not in (".", "..")
        )

    def read_range(self, path, offset, count):
        node = self.node(path)
        if node.directory:
            raise OSError(21, "is a directory")
        return self.data(node, offset, count)

    def readbytes(self, path):
        if self.node(path).size > 4 << 20:
            raise OSError(27, "use a ranged read for large files")
        return self.read_range(path, 0, 4 << 20)

    def read(self, path):
        return self.readbytes(path).decode()

    def sync(self):
        if not self.ro:
            self.cache.flush()
            self.disk.flush()

    def check(self):
        require(
            self.blocks <= 8 << 20 and self.inodes <= 1048576, "filesystem too large for full check"
        )
        used = bytearray(ceil(self.blocks, 8))
        used_count = 0
        links = {}
        todo = [(2, 2)]
        seen = set()
        fb = fi = 0
        dirs = [0] * self.groups
        alloc = set()
        for g, (base, end, bb, ib, it) in enumerate(self.layout):
            bm, im = self.cache.get(bb), self.cache.get(ib)
            require(all(bit(bm, j - base) for j in range(base, it + self.table)))
            counts = [
                sum(not bit(m, i) for i in range(n)) for m, n in ((bm, end - base), (im, self.ipg))
            ]
            require(counts == [u(self.desc(g), i, 2) for i in (12, 14)], "ext2 bitmap counts")
            fb += counts[0]
            fi += counts[1]
            for i in range(self.ipg):
                ino = g * self.ipg + i + 1
                if ino <= 10:
                    require(bit(im, i))
                if bit(im, i) and (ino == 2 or ino > 10):
                    require(len(alloc) < 32768, "too many active inodes")
                    alloc.add(ino)
        require((fb, fi) == (u(self.superblock(), 12), u(self.superblock(), 16)), "ext2 totals")

        def walk(b, depth):
            if not b:
                return 0
            nonlocal used_count
            require(not bit(used, self.valid(b)), "duplicate block")
            used[b // 8] |= 1 << (b % 8)
            used_count += 1
            if not depth:
                return 1
            buf = self.cache.get(b)
            return 1 + sum(walk(u(buf, i), depth - 1) for i in range(0, self.size, 4))

        while todo:
            ino, parent = todo.pop()
            node = self.inode(ino)
            if ino in seen:
                require(not node.directory, "directory cycle")
                continue
            seen.add(ino)
            r = node.raw()
            if u(r, 0, 2) >> 12 == 10 and u(r, 28) == 0:
                require(node.size < 60)
            else:
                blocks = sum(walk(u(r, 40 + 4 * i), max(i - 11, 0)) for i in range(15))
                require(blocks * self.size // 512 == u(r, 28), "bad i_blocks")
            if node.directory:
                dirs[(ino - 1) // self.ipg] += 1
                names = {}
                for b, i, n, child, key in self.entries(node):
                    if not child:
                        continue
                    require(len(names) < 32768 and key not in names)
                    names[key] = child
                    links[child] = links.get(child, 0) + 1
                    if key not in (".", ".."):
                        todo.append((child, ino))
                require(
                    names.get(".") == ino and names.get("..") == parent, "invalid directory parent"
                )
        require(alloc == seen, "unreachable inode")
        for ino in seen:
            require(links.get(ino) == self.inode(ino).links, "link count")
        for g, n in enumerate(dirs):
            require(n == u(self.desc(g), 16, 2), "directory count")
        return len(seen), used_count

    def change(self, fn, *args):
        if self.ro:
            raise OSError(30, "read-only ext2")
        c = self.cache
        if c.pending is not None:
            return fn(*args)
        if fn.__name__ in ("act", "create"):
            self.paths.clear()
        c.pending = {}
        try:
            result = fn(*args)
            try:
                for b, block in c.pending.items():
                    c.store(b, bytes(block))
                    c.dirty.add(b)
                if getattr(self, "synchronous", False):
                    self.sync()
            except Exception:
                self.ro = c.ro = True
                raise
            return result
        finally:
            c.pending = None

    def edit(self, b):
        pending = self.cache.pending
        require(pending is not None and not self.ro)
        if b not in pending:
            require(len(pending) < self.cache.limit, "ext2 transaction limit")
            pending[b] = bytearray(self.cache.get(b))
        return pending[b]

    def save(self, i, r):
        b, k = self.location(i)
        self.edit(b)[k : k + self.isize] = r

    def adjust(self, g, inode, delta, directory=False):
        b, k = divmod(32 * g, self.size)
        desc = self.edit(self.gdt + b)
        off = k + 12 + inode * 2
        put(desc, off, u(desc, off, 2) + delta, 2)
        if directory:
            put(desc, k + 16, u(desc, k + 16, 2) - delta, 2)
        s = self.edit(self.first)
        off = 1024 % self.size + 12 + inode * 4
        put(s, off, u(s, off) + delta)
        put(s, 1024 % self.size + 48, int(time.time()))

    def allocate(self, inode=False, directory=False):
        for g, (base, end, bb, ib, it) in enumerate(self.layout):
            if not u(self.desc(g), 12 + inode * 2, 2):
                continue
            block = ib if inode else bb
            bm = self.edit(block)
            m = self.ipg if inode else end - base
            start = self.hints.get(block, 0)
            for j in range(m):
                i = (j + start) % m
                if not bit(bm, i):
                    bm[i // 8] |= 1 << (i % 8)
                    self.hints[block] = (i + 1) % m
                    self.adjust(g, inode, -1, directory)
                    if inode:
                        return g * self.ipg + i + 1
                    b = self.valid(base + i)
                    require(len(self.cache.pending) < self.cache.limit)
                    self.cache.pending[b] = bytearray(self.size)
                    return b
            raise OSError(5, "ext2 free map")
        raise OSError(28, "ext2 full")

    def free(self, v, inode=False, directory=False):
        g, i = divmod(v - 1, self.ipg) if inode else divmod(self.valid(v) - self.first, self.bpg)
        bm = self.edit(self.layout[g][3 if inode else 2])
        require(bit(bm, i))
        bm[i // 8] ^= 1 << (i % 8)
        self.adjust(g, inode, 1, directory)

    def ensure(self, r, k):
        data, off = r, 40
        for i in self.indices(k):
            p = off + 4 * i
            b = u(data, p)
            if not b:
                b = self.allocate()
                put(data, p, b)
                put(r, 28, u(r, 28) + self.size // 512)
            data, off = self.edit(self.valid(b)), 0
        return b

    def update(self, node, r):
        for i in (12, 16):
            put(r, i, int(time.time()))
        self.save(node.ino, r)

    def resize(self, node, length):
        r = bytearray(node.raw())
        if length < node.size and u(r, 28):
            B = self.size
            keep = ceil(length, B)

            def prune(buf, pos, start, depth):
                b = u(buf, pos)
                span = (B // 4) ** depth
                if not b or start + span <= keep:
                    return
                self.valid(b)
                if depth:
                    index = self.edit(b)
                    for j in range(B // 4):
                        prune(index, 4 * j, start + j * (span // (B // 4)), depth - 1)
                    if any(index):
                        return
                self.free(b)
                put(buf, pos, 0)
                put(r, 28, u(r, 28) - B // 512)

            start = 0
            for i in range(15):
                depth = max(i - 11, 0)
                prune(r, 40 + 4 * i, start, depth)
                start += (B // 4) ** depth
            k, tail = divmod(length, B)
            if tail:
                b = self.pointer(r, k)
                if b:
                    self.edit(b)[tail:] = bytes(B - tail)
        put(r, 4, length)
        self.update(node, r)

    def truncate(self, path, length=0):
        node = self.node(path)
        require(u(node.raw(), 0, 2) >> 12 == 8 and 0 <= length < 2**32)
        self.change(self.resize, node, length)

    def _write(self, node, offset, data):
        r = bytearray(node.raw())
        require(0 <= offset <= 0xFFFFFFFF - len(data))
        while data:
            k, start = divmod(offset, self.size)
            n = min(len(data), self.size - start)
            block = self.edit(self.ensure(r, k))
            block[start : start + n] = data[:n]
            data = data[n:]
            offset += n
        put(r, 4, max(node.size, offset))
        self.update(node, r)

    def write_range(self, path, offset, data):
        node = self.node(path)
        require(u(node.raw(), 0, 2) >> 12 == 8)
        for i in range(0, len(data), 131072):
            self.change(self._write, node, offset + i, memoryview(data)[i : i + 131072])

    def writebytes(self, path, data):
        try:
            self.truncate(path)
        except OSError as e:
            if e.errno != 2:
                raise
            self.change(self.create, path, 0x81A4)
        if data:
            self.write_range(path, 0, data)

    def write(self, path, data):
        self.writebytes(path, data.encode())

    def parent(self, path):
        p, name = path.rsplit("/", 1)
        require(name not in ("", ".", "..") and "\0" not in name and len(name.encode()) <= 255)
        node = self.node(p)
        require(node.directory and not u(node.raw(), 32), "unsupported indexed directory write")
        return node, name

    def record(self, b, i, n, node, key):
        buf = self.edit(b)
        name = key.encode()
        put(buf, i, node.ino)
        put(buf, i + 4, n, 2)
        buf[i + 6] = len(name)
        buf[i + 7] = {8: 1, 4: 2, 10: 7}[u(node.raw(), 0, 2) >> 12]
        buf[i + 8 : i + 8 + len(name)] = name

    def add(self, parent, name, node):
        need = 8 + len(name.encode())
        slot = None
        for b, i, n, ino, key in self.entries(parent):
            if ino and key == name:
                raise OSError(17, "already exists")
            used = (11 + len(key.encode())) & ~3 if ino else 0
            if n - used >= need:
                slot = (b, i, n, used)
        r = bytearray(parent.raw())
        if not slot:
            b = self.ensure(r, parent.size // self.size)
            i, n, used = 0, self.size, 0
            put(r, 4, parent.size + self.size)
        else:
            b, i, n, used = slot
        if used:
            put(self.edit(b), i + 4, used, 2)
        self.record(b, i + used, n - used, node, name)
        if node.directory:
            put(r, 26, parent.links + 1, 2)
        self.update(parent, r)

    def create(self, path, mode, target=None):
        parent, name = self.parent(path)
        directory = mode >> 12 == 4
        ino = self.allocate(True, directory)
        node = Inode(self, ino)
        r = bytearray(self.isize)
        put(r, 0, mode, 2)
        put(r, 26, 2 if directory else 1, 2)
        put(r, 8, int(time.time()))
        if directory:
            b = self.ensure(r, 0)
            put(r, 4, self.size)
        if target is not None and len(target) < 60:
            r[40 : 40 + len(target)] = target
            put(r, 4, len(target))
        self.update(node, r)
        if directory:
            self.record(b, 0, 12, node, ".")
            self.record(b, 12, self.size - 12, parent, "..")
        if target is not None and len(target) >= 60:
            self._write(node, 0, target)
        self.add(parent, name, node)

    def mkdir(self, path):
        self.change(self.create, path, 0x41ED)

    def symlink(self, target, path):
        require(0 < len(target.encode()) < min(self.size, 4096))
        self.change(self.create, path, 0xA1FF, target.encode())

    def link(self, src, dst):
        def act():
            node = self.node(src)
            require(not node.directory)
            self.add(*self.parent(dst), node)
            r = bytearray(node.raw())
            put(r, 26, node.links + 1, 2)
            self.update(node, r)

        self.change(act)

    def unlink(self, parent, name, node):
        for b, i, n, ino, key in self.entries(parent):
            if ino and name == key:
                put(self.edit(b), i, 0)
                r = bytearray(parent.raw())
                if node.directory:
                    put(r, 26, parent.links - 1, 2)
                self.update(parent, r)
                return
        raise OSError(2, "no such file")

    def remove(self, path, directory=False):
        def act():
            node = self.node(path)
            require(node.directory == directory)
            if directory and self.listdir(path):
                raise OSError(39, "directory not empty")
            self.unlink(*self.parent(path), node)
            if directory or node.links == 1:
                self.resize(node, 0)
                self.free(node.ino, True, directory)
                self.save(node.ino, bytes(self.isize))
            else:
                r = bytearray(node.raw())
                put(r, 26, node.links - 1, 2)
                self.update(node, r)

        self.change(act)

    def move(self, src, dst):
        def act():
            node = self.node(src)
            require(not (dst + "/").startswith(src + "/"))
            p, name = self.parent(dst)
            try:
                existing = self.lookup(p, name)
            except OSError as e:
                if e.errno != 2:
                    raise
            else:
                if existing.ino == node.ino:
                    return
                self.remove(dst, node.directory)
            self.unlink(*self.parent(src), node)
            self.add(p, name, node)
            if node.directory:
                for b, i, n, ino, key in self.entries(node):
                    if key == "..":
                        put(self.edit(b), i, p.ino)
                        break

        self.change(act)


def format_empty(disk, uuid, B=4096):
    """Caller must exclusively own a verified blank target."""
    require(not disk.readonly and not disk.busy() and len(uuid) == 16)
    require(B in (1024, 2048, 4096) and B >= disk.sector)
    first = int(B == 1024)
    total = disk.capacity() // B
    bpg = B * 8
    groups = ceil(total - first, bpg)
    require(0 < groups <= 512 and total >= 1024)
    ipg = 1024
    table = ipg * 128 // B
    desc = bytearray(ceil(groups * 32, B) * B)
    extra = 1 + len(desc) // B
    if total - first - (groups - 1) * bpg <= extra + table + 3:
        groups -= 1
        total = first + groups * bpg
    s = bytearray(1024)
    log = {1024: 0, 2048: 1, 4096: 2}[B]
    free = total - first - groups * (extra + table + 2) - 1
    for i, v in (
        (0, groups * ipg),
        (4, total),
        (12, free),
        (16, groups * ipg - 10),
        (20, first),
        (24, log),
        (28, log),
        (32, bpg),
        (36, bpg),
        (40, ipg),
        (48, int(time.time())),
        (64, int(time.time())),
        (76, 1),
        (84, 11),
        (96, 2),
        (100, 2),
    ):
        put(s, i, v)
    for i, v in ((54, 65535), (56, 0xEF53), (58, 1), (60, 1), (88, 128)):
        put(s, i, v, 2)
    s[104:120] = uuid
    s[120:128] = b"PYOSROOT"

    def write(b, data):
        disk.write_blocks(b * (B // disk.sector), data)

    def bitmap(n, used):
        m = bytearray(b"\xff" * B)
        m[: n // 8] = bytes(n // 8)
        if n % 8:
            m[n // 8] = 256 - (1 << (n % 8))
        for j in range(used):
            m[j // 8] |= 1 << (j % 8)
        return m

    for g in range(groups):
        b = first + g * bpg
        count = min(bpg, total - b)
        used = extra + table + 2 + int(g == 0)
        reserved = 0 if g else 10
        for j in range(3):
            put(desc, g * 32 + j * 4, b + extra + j)
        for j, v in enumerate((count - used, ipg - reserved, int(g == 0))):
            put(desc, g * 32 + 12 + 2 * j, v, 2)
        write(b + extra, bitmap(count, used))
        write(b + extra + 1, bitmap(ipg, reserved))
        it = bytearray(table * B)
        if not g:
            for j, v in ((0, 0x41ED), (26, 2)):
                put(it, 128 + j, v, 2)
            for j, v in ((4, B), (28, B // 512), (40, b + used - 1)):
                put(it, 128 + j, v)
            root = bytearray(B)
            for off, key, n in ((0, b".", 12), (12, b"..", B - 12)):
                put(root, off, 2)
                put(root, off + 4, n, 2)
                root[off + 6 : off + 8 + len(key)] = bytes([len(key), 2]) + key
            write(b + used - 1, root)
        write(b + extra + 2, it)
    for g in reversed(range(groups)):
        b = first + g * bpg
        put(s, 90, g, 2)
        block = bytearray(B)
        off = 0 if g else 1024 % B
        block[off : off + 1024] = s
        write(b + 1, desc)
        write(b, block)
    disk.flush()
    disk.invalidate()
