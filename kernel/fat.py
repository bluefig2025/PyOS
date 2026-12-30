"""PyFS FAT32. Serialized metadata transactions and copy-on-replace data."""

from kernel.binary import u, put
from kernel.vfs import Node

EOC = 0xFFFFFFF
POSITIONS = (1, 3, 5, 7, 9, 14, 16, 18, 20, 22, 24, 28, 30)


def checksum(alias):
    v = 0
    for b in alias:
        v = (((v & 1) << 7) + (v >> 1) + b) & 255
    return v


def validate_name(name):
    if (
        not name
        or len(name) > 255
        or name[-1] in " ."
        or any(ord(c) < 32 or ord(c) > 126 or c in '"*/:<>?\\|' for c in name)
    ):
        raise ValueError("invalid FAT name")


def short(e):
    s = "".join(chr(b) if 32 <= b <= 126 else "?" for b in e[:11])
    base, ext = s[:8].rstrip(), s[8:].rstrip()
    if e[12] & 8:
        base = base.lower()
    if e[12] & 16:
        ext = ext.lower()
    return base + ("." + ext if ext else "")


def longname(entries, alias):
    if not 1 <= len(entries) <= 20:
        return None
    s = ""
    end = False
    for j in range(len(entries)):
        e = entries[-1 - j]
        if (
            e[0] != ((j + 1) | (64 if j == len(entries) - 1 else 0))
            or e[13] != checksum(alias)
            or e[12]
            or u(e, 26, 2)
        ):
            return None
        for pos in POSITIONS:
            v = u(e, pos, 2)
            if end:
                if v != 65535:
                    return None
            elif not v:
                end = True
            elif v < 32 or v > 126:
                return None
            else:
                s += chr(v)
    try:
        validate_name(s)
    except ValueError:
        return None
    return s


def records(name, aliases):
    validate_name(name)
    pieces = name.upper().rsplit(".", 1)

    def clean(s):
        return "".join(c for c in s if c.isalpha() or c.isdigit() or c in "_-$")

    stem = clean(pieces[0]) or "FILE"
    ext = clean(pieces[1])[:3] if len(pieces) == 2 else ""
    for i in range(10000):
        tail = "~" + str(i) if i else ""
        base = stem[: 8 - len(tail)] + tail
        alias = (base + " " * (8 - len(base)) + ext + " " * (3 - len(ext))).encode()
        if alias not in aliases:
            break
    else:
        raise OSError("FAT aliases exhausted")
    final = bytearray(32)
    final[:11] = alias
    final[11] = 32
    # No RTC. FAT's earliest valid date, without claiming a real modification time.
    for i in (16, 18, 24):
        put(final, i, 33, 2)
    chunks = []
    if short(final) != name:
        for pos in range(0, len(name), 13):
            part = name[pos : pos + 13]
            e = bytearray(32)
            e[0] = pos // 13 + 1
            if pos + 13 >= len(name):
                e[0] |= 64
            e[11] = 15
            e[13] = checksum(alias)
            for j, index in enumerate(POSITIONS):
                put(e, index, ord(part[j]) if j < len(part) else 0 if j == len(part) else 65535, 2)
            chunks.insert(0, e)
    chunks.append(final)
    return chunks


def cluster(e):
    return u(e, 20, 2) << 16 | u(e, 26, 2)


def set_cluster(e, c):
    put(e, 20, c >> 16, 2)
    put(e, 26, c & 65535, 2)


class FAT:
    kind = "fat32"

    def __init__(self, d, readonly=False):
        self.disk = d
        # Volatile metadata belongs to an entry, independent of its long
        # name, case or 8.3 alias. Never write Unix metadata onto FAT.
        self.attributes = {}
        self.ro = readonly or d.readonly
        boot = d.read_blocks(0)
        self.ss = u(boot, 11, 2)
        self.spc = boot[13]
        self.res = u(boot, 14, 2)
        self.copies = boot[16]
        self.width = u(boot, 36)
        self.total = u(boot, 32)
        self.root = u(boot, 44)
        self.info = u(boot, 48, 2)
        self.label = boot[71:82].rstrip()
        self.data = self.res + self.width * self.copies
        self.cs = self.ss * self.spc
        if (
            boot[510:512] != b"\x55\xaa"
            or self.ss != d.sector
            or not self.spc
            or self.spc & (self.spc - 1)
            or self.cs > 65536
            or self.copies not in (1, 2)
            or not 0 < self.info < self.res
            or u(boot, 17, 2)
            or u(boot, 22, 2)
            or u(boot, 42, 2)
            or not self.data < self.total <= d.count
        ):
            raise ValueError("invalid FAT32 BPB")
        self.limit = (self.total - self.data) // self.spc + 2
        if (
            not 65527 <= self.limit <= min(0xFFFFFF0, self.width * self.ss // 4)
            or self.width * self.ss > 4194304
        ):
            raise ValueError("unsupported FAT32 geometry")
        flags = u(boot, 40, 2)
        self.indices = [flags & 15] if flags & 128 else list(range(self.copies))
        if self.indices[0] >= self.copies:
            raise ValueError("invalid active FAT")
        self.table = bytearray(d.read_blocks(self.res + self.width * self.indices[0], self.width))
        for i in self.indices[1:]:
            if self.table != d.read_blocks(self.res + self.width * i, self.width):
                raise ValueError("FAT mirrors disagree")
        if self.get(0) & 255 != boot[21] or self.get(1) < 0xFFFFFF8:
            raise ValueError("invalid or unclean FAT")
        fs = d.read_blocks(self.info)
        if u(fs, 0) != 0x41615252 or u(fs, 484) != 0x61417272 or u(fs, 508) != 0xAA550000:
            raise ValueError("invalid FSInfo")
        self.free = u(fs, 488)
        self.hint = u(fs, 492)
        if not self.valid(self.hint):
            self.hint = 2
        if self.free == 0xFFFFFFFF:
            self.free = sum(1 for i in range(2, self.limit) if not self.get(i))
        if self.free > self.limit - 2:
            raise ValueError("FSInfo free count")
        self.chain(self.root)
        self.pending = None
        self.hits = 0

    def capacity(self):
        return (self.limit - 2) * self.cs, self.free * self.cs

    def valid(self, c):
        return 2 <= c < self.limit

    def get(self, c):
        self.hits = getattr(self, "hits", 0) + 1
        return u(self.table, c * 4) & EOC

    def chain(self, c):
        result = []
        seen = set()
        while True:
            if not self.valid(c) or c in seen:
                raise OSError("invalid or cyclic FAT chain")
            if len(result) >= 65536:
                raise OSError("chain too large")
            seen.add(c)
            result.append(c)
            c = self.get(c)
            if c >= 0xFFFFFF8:
                return result

    def lba(self, c):
        if not self.valid(c):
            raise OSError("bad cluster")
        return self.data + (c - 2) * self.spc

    def entries(self, parent):
        for c in self.chain(parent):
            start = self.lba(c)
            data = self.disk.read_blocks(start, self.spc)
            for i in range(0, self.cs, 32):
                yield (start + i // self.ss, i % self.ss), data[i : i + 32]

    def listing(self, parent):
        seq = []
        slots = []
        for loc, e in self.entries(parent):
            if not e[0]:
                break
            if e[0] != 229 and e[11] == 15:
                seq.append(e)
                slots.append(loc)
                if len(seq) > 20:
                    seq, slots = [], []
                continue
            if e[0] != 229 and not e[11] & 8:
                name = longname(seq, e[:11])
                if not name:
                    slots = []
                yield name or short(e), e, slots + [loc]
            seq, slots = [], []

    def lookup(self, parent, name):
        for item in self.listing(parent):
            if name.lower() in (item[0].lower(), short(item[1]).lower()):
                return item

    def directory(self, path):
        c = self.root
        for name in path.split("/"):
            if not name:
                continue
            item = self.lookup(c, name)
            if not item:
                raise OSError("no such file or directory: " + path)
            if not item[1][11] & 16:
                raise OSError("not a directory")
            c = cluster(item[1])
            if not self.valid(c):
                raise OSError("invalid subdirectory")
        return c

    def resolve(self, path):
        base, name = path.rsplit("/", 1)
        parent = self.directory(base)
        return parent, name, self.lookup(parent, name)

    def node(self, path):
        if path == "/":
            return Node(True)
        item = self.resolve(path)[2]
        if not item:
            raise OSError("no such file or directory: " + path)
        e = item[1]
        key = item[2][-1]
        node = self.attributes.get(key)
        if node is None:
            node = Node(bool(e[11] & 16))
            node.uid = node.gid = 1000
            node.mode = 0o700
            node.fat_slot = key
        node.size = u(e, 28)
        node.readonly = self.ro or bool(e[11] & 1)
        return node

    def listdir(self, path):
        return sorted(
            name for name, _, _ in self.listing(self.directory(path)) if name not in (".", "..")
        )

    def readbytes(self, path):
        item = self.resolve(path)[2]
        if not item:
            raise OSError("no such file or directory: " + path)
        e = item[1]
        if e[11] & 16:
            raise OSError("is a directory")
        size = u(e, 28)
        if size > 4194304:
            raise OSError("file exceeds 4 MiB limit")
        if not size:
            return b""
        chain = self.chain(cluster(e))
        if len(chain) * self.cs < size:
            raise OSError("short FAT chain")
        out = bytearray(size)
        i = 0
        while i * self.cs < size:
            j = i + 1
            while (
                j < len(chain) and chain[j] == chain[j - 1] + 1 and (j - i + 1) * self.cs <= 65536
            ):
                j += 1
            end = min(size, j * self.cs)
            out[i * self.cs : end] = self.disk.read_blocks(self.lba(chain[i]), (j - i) * self.spc)[
                : end - i * self.cs
            ]
            i = j
        return bytes(out)

    def read(self, path):
        return self.readbytes(path).decode()

    def edit(self, sector):
        if sector not in self.pending:
            self.pending[sector] = bytearray(self.disk.read_blocks(sector))
        return self.pending[sector]

    def link(self, c, value):
        if not self.valid(c):
            raise OSError("bad FAT update")
        if c not in self.old:
            self.old[c] = u(self.table, c * 4)
        put(self.table, c * 4, (self.old[c] & 0xF0000000) | value)
        self.dirty.add(c * 4 // self.ss)

    def allocate(self, n):
        if n > self.free:
            raise OSError("no space left")
        chain = []
        c = self.hint
        for _ in range(self.limit - 2):
            if not self.get(c):
                if chain:
                    self.link(chain[-1], c)
                self.link(c, EOC)
                chain.append(c)
                if len(chain) == n:
                    self.free -= n
                    self.hint = c + 1 if self.valid(c + 1) else 2
                    return chain
            c = c + 1 if self.valid(c + 1) else 2
        raise OSError("no space left")

    def sync(self):
        self.disk.flush()

    def transaction(self, fn):
        if self.ro:
            raise OSError("read-only filesystem")
        if self.pending is not None:
            raise OSError("busy FAT transaction")
        self.pending, self.dirty, self.old = {}, set(), {}
        free, hint = self.free, self.hint
        undo = []
        try:
            fn()
            info = self.edit(self.info)
            put(info, 488, self.free)
            put(info, 492, self.hint)
            writes = []
            for k in self.dirty:
                for copy in self.indices:
                    writes.append(
                        (
                            self.res + copy * self.width + k,
                            self.table[k * self.ss : (k + 1) * self.ss],
                        )
                    )
            # New data was written into free space. Publish allocations before directory entries.
            writes.extend(self.pending.items())
            for lba, data in writes:
                undo.append((lba, self.disk.read_blocks(lba)))
                self.disk.write_blocks(lba, data)
            self.sync()
        except Exception as err:
            if self.disk.controller and (self.disk.parent or self.disk).log:
                (self.disk.parent or self.disk).log(
                    "ERROR", self.disk.name + " FAT update: " + str(err)
                )
            self.free, self.hint = free, hint
            for c, value in self.old.items():
                put(self.table, c * 4, value)
            if undo:
                try:
                    for lba, data in reversed(undo):
                        self.disk.write_blocks(lba, data)
                    self.sync()
                except Exception:
                    self.ro = True
                    raise OSError("rollback failed; volume forced read-only")
            raise
        finally:
            self.pending = self.old = self.dirty = None

    def slots(self, parent, n):
        free = []
        end = False
        for loc, e in self.entries(parent):
            if len(free) == n:
                if end:
                    self.edit(loc[0])[loc[1]] = 0
                return free
            if not e[0]:
                end = True
            if end or e[0] == 229:
                free.append(loc)
            else:
                free = []
        last = self.chain(parent)[-1]
        while len(free) < n:
            new = self.allocate(1)[0]
            self.disk.write_blocks(self.lba(new), bytes(self.cs))
            self.link(last, new)
            last = new
            for i in range(0, self.cs, 32):
                free.append((self.lba(new) + i // self.ss, i % self.ss))
        return free[:n]

    def update(self, path, data, directory=False, delete=False):
        parent, name, item = self.resolve(path)
        validate_name(name)
        old = []
        if item:
            _, e, slots = item
            if e[11] & 1:
                raise OSError("read-only file")
            if directory and not delete:
                raise OSError("already exists")
            if bool(e[11] & 16) != directory:
                raise OSError("wrong file type")
            if cluster(e):
                old = self.chain(cluster(e))
            if directory and self.listdir(path):
                raise OSError("directory not empty")
        elif delete:
            raise OSError("no such file or directory")
        if delete:
            for lba, index in slots:
                self.edit(lba)[index] = 229
        else:
            if item:
                records_to_write = [bytearray(e)]
                slots = slots[-1:]
            else:
                aliases = set(e[:11] for _, e, _ in self.listing(parent))
                records_to_write = records(name, aliases)
                slots = self.slots(parent, len(records_to_write))
            e = records_to_write[-1]
            if len(data) > 4194304:
                raise ValueError("file exceeds 4 MiB limit")
            chain = (
                self.allocate(1)
                if directory
                else self.allocate((len(data) + self.cs - 1) // self.cs) if data else []
            )
            set_cluster(e, chain[0] if chain else 0)
            put(e, 28, len(data))
            if directory:
                e[11] = 16
                data = bytearray(self.cs)
                for off, title, c in (
                    (0, b".          ", chain[0]),
                    (32, b"..         ", 0 if parent == self.root else parent),
                ):
                    dot = bytearray(e)
                    dot[:11] = title
                    set_cluster(dot, c)
                    data[off : off + 32] = dot
            i = 0
            while i < len(chain):
                j = i + 1
                while (
                    j < len(chain)
                    and chain[j] == chain[j - 1] + 1
                    and (j - i + 1) * self.cs <= 65536
                ):
                    j += 1
                chunk = data[i * self.cs : j * self.cs]
                self.disk.write_blocks(
                    self.lba(chain[i]), chunk + bytes((j - i) * self.cs - len(chunk))
                )
                i = j
            for (lba, index), record in zip(slots, records_to_write):
                self.edit(lba)[index : index + 32] = record
        for c in old:
            self.link(c, 0)
        self.free += len(old)
        if old:
            self.hint = min(self.hint, min(old))

    def writebytes(self, path, data):
        self.transaction(lambda: self.update(path, data))

    def write(self, path, data):
        self.writebytes(path, data.encode())

    def mkdir(self, path):
        self.transaction(lambda: self.update(path, b"", True))

    def remove(self, path, directory=False):
        slot = self.node(path).fat_slot
        self.transaction(lambda: self.update(path, b"", directory, True))
        self.attributes.pop(slot, None)

    def same(self, a, b):
        dest = self.resolve(b)[2]
        return dest is not None and self.resolve(a)[2][2][-1] == dest[2][-1]
