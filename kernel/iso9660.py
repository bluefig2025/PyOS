"""Read the application extent of a PyOS ISO9660 live volume."""

from kernel.binary import u

SECTOR = 2048
CHUNK = 32 * SECTOR


class Archive:
    def __init__(self, read_blocks, allocate):
        self.allocate = allocate
        self.free = []
        self.blocks = read_blocks
        self.batch = 1
        self.cache = {}
        self.hits = self.misses = self.io_ms = self.slowest_ms = 0
        self.clock = None
        pvd = read_blocks(16, 1)
        if (
            len(pvd) != SECTOR
            or pvd[:7] != b"\x01CD001\x01"
            or not pvd[40:72].startswith(b"PYOS_")
            or u(pvd, 128, 2) != SECTOR
        ):
            raise ValueError("not a PyOS ISO9660 disc")
        self.sectors = u(pvd, 80)
        root, length = self.extent(pvd[156:190])
        if length > CHUNK:
            raise ValueError("oversized ISO root")
        directory = read_blocks(root, (length + SECTOR - 1) // SECTOR)
        pos = 0
        self.index = None
        self.size = 0
        while pos < length:
            n = u(directory, pos, 1)
            if not n:
                pos = (pos // SECTOR + 1) * SECTOR
                continue
            record = directory[pos : pos + n]
            if n < 34 or pos + n > length or len(record) != n or record[32] > n - 33:
                raise ValueError("invalid ISO record")
            name = record[33 : 33 + record[32]].split(b";")[0]
            if name == b"EFI.IMG" and not record[25] & 0x82:
                self.esp = self.extent(record)
            if name == b"APPS.BIN" and not record[25] & 0x82:
                self.start, self.size = self.extent(record)
            if name == b"APPS.IDX" and not record[25] & 0x82:
                self.index = self.extent(record)
            pos += n
        if not self.size or not self.index:
            raise ValueError("missing application extent or directory")

    def match(self, expected):
        # Several sticks can be attached. Compare the mounted directory with
        # the one that the firmware loader passed to this kernel.
        start, size = self.index
        if size != len(expected) + 8:
            raise ValueError("different ISO application directory")
        for i in range(0, size, CHUNK):
            length = min(size - i, CHUNK)
            block = self.blocks(start + i // SECTOR, (length + SECTOR - 1) // SECTOR)
            skip = 0 if i else 8
            if block[skip:length] != expected[i + skip - 8 : i + length - 8]:
                raise ValueError("ISO application directory mismatch")

    def extent(self, record):
        lba, length = u(record, 2), u(record, 10)
        if (
            not length
            or not lba
            or record[1]
            or record[26]
            or record[27]
            or lba * SECTOR + length > self.sectors * SECTOR
        ):
            raise ValueError("invalid ISO extent")
        return lba, length

    def validate(self, index):
        end = 0
        for off, size in index.values():
            if off != end or size < 0:
                raise ValueError("invalid application extent")
            end = off + size
        if end != self.size:
            raise ValueError("ISO and EFI directory size mismatch")

    def slot(self):
        if not self.free and self.allocate:
            slab = self.allocate()
            if slab is None:
                self.allocate = None
            else:
                self.free.extend(slab[i : i + CHUNK] for i in range(0, len(slab), CHUNK))
        if self.free:
            return self.free.pop()
        if self.cache:
            return self.cache.pop(next(iter(self.cache)))
        return None

    def read(self, off, n):
        if off < 0 or n < 0 or off + n > self.size:
            raise OSError("ISO read outside application extent")
        pieces = []
        while n:
            key, skip = divmod(off, CHUNK)
            data = self.cache.pop(key, None)
            if data is None:
                # Merge contiguous misses only within this request. Cache
                # slots stay 64 KiB even on drives supporting longer reads.
                chunks = 1
                while (chunks < self.batch and chunks * CHUNK < skip + n
                       and key + chunks not in self.cache):
                    chunks += 1
                length = min(self.size - key * CHUNK, chunks * CHUNK)
                count = (length + SECTOR - 1) // SECTOR
                start = self.clock() if self.clock else 0
                data = self.blocks(self.start + key * 32, count)
                if self.clock:
                    elapsed = self.clock() - start
                    self.io_ms += elapsed
                    self.slowest_ms = max(self.slowest_ms, elapsed)
                if len(data) != count * SECTOR:
                    raise OSError("short optical read")
                self.misses += 1
                view = memoryview(data)
                for i in range(chunks):
                    block = self.slot()
                    if block is None:
                        break
                    part = view[i * CHUNK : min(length, (i + 1) * CHUNK)]
                    block[:len(part)] = part
                    self.cache[key + i] = block
                take = min(n, length - skip)
            else:
                self.hits += 1
                self.cache[key] = data
                take = min(n, CHUNK - skip)
            # Copy before a later miss can recycle this slot.
            part = bytes(data[skip : skip + take])
            if take == n and not pieces:
                return part
            pieces.append(part)
            off += take
            n -= take
        return b"".join(pieces)

    def report(self):
        return "ISO9660 APPS.BIN bytes=%d cache=%d/%d KiB hits=%d reads=%d\n" % (
            self.size,
            len(self.cache) * 64,
            (len(self.cache) + len(self.free)) * 64,
            self.hits,
            self.misses,
        )


def mount(read_blocks, hw):
    size = int.from_bytes(hw.app(0, 0, 8), "little")
    if not 0 < size < 1048576:
        raise ValueError("invalid ISO index")
    volume = Archive(read_blocks, lambda: hw.app(8))
    volume.clock = getattr(hw, "ticks_ms", None)
    volume.match(hw.app(0, 0, 8 + size))
    return volume
