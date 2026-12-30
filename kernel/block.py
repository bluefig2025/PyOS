"""Synchronous PyBlock. Requests are split at DMA bounce-buffer boundaries."""


class Disk:
    def __init__(self, controller, count, sector, readonly=False):
        if count <= 0 or sector not in (512, 1024, 2048, 4096):
            raise ValueError("invalid geometry")
        self.controller = controller
        self.count, self.sector, self.readonly = count, sector, readonly
        self.parent = None
        self.partitions = []
        self.start = 0
        self.name = ""
        self.identifier = ""
        self.removable = None
        self.driver = controller.name
        self.error = self.table = self.fstype = self.mount = ""
        self.reads = self.writes = self.errors = 0
        self.cache = {}
        self.fifo = []
        self.hits = self.misses = self.evictions = 0
        self.log = None
        self.online = True
        self.physical = sector

    def busy(self):
        return bool(self.mount) or any(p.busy() for p in self.partitions)

    def capacity(self):
        return self.count * self.sector

    def check(self, lba, n):
        if not self.online:
            raise OSError("disk offline")
        if (
            not isinstance(lba, int)
            or not isinstance(n, int)
            or lba < 0
            or n <= 0
            or n > self.count - lba
        ):
            raise ValueError("block bounds")

    def request(self, op, lba, n, data=None):
        try:
            return self.controller.request(op, lba, n, data)
        except Exception as err:
            self.errors += 1
            self.error = str(err)
            if self.log:
                self.log("ERROR", self.name + " op=%d lba=%d " % (op, lba) + self.error)
            raise OSError(self.name + ": " + self.error)

    def read_blocks(self, lba, count=1):
        self.check(lba, count)
        if count * self.sector > 4194304:
            raise ValueError("read limited to 4 MiB")
        if self.parent:
            return self.parent.read_blocks(self.start + lba, count)
        # Partitions share the physical device's clean, single-sector FIFO.
        if count == 1:
            if lba in self.cache:
                self.hits += 1
                return self.cache[lba]
            self.misses += 1
            data = bytes(self.request(0, lba, 1))
            self.reads += 1
            if len(data) != self.sector:
                raise OSError("short block read")
            if len(self.fifo) == 32:
                del self.cache[self.fifo.pop(0)]
                self.evictions += 1
            self.fifo.append(lba)
            self.cache[lba] = data
            return data
        chunks = []
        while count:
            n = min(count, 65536 // self.sector)
            chunks.append(self.request(0, lba, n))
            self.reads += 1
            lba += n
            count -= n
        return b"".join(chunks)

    def read_into(self, lba, buffer):
        """Fill an existing bytearray without assembling a full-size temporary."""
        if not isinstance(buffer, bytearray) or len(buffer) % self.sector:
            raise ValueError("aligned bytearray required")
        self.check(lba, len(buffer) // self.sector)
        for start in range(0, len(buffer), 65536):
            size = min(65536, len(buffer) - start)
            chunk = self.read_blocks(lba, size // self.sector)
            if len(chunk) != size:
                raise OSError("short block read")
            buffer[start : start + size] = chunk
            lba += size // self.sector
        return len(buffer)

    def write_blocks(self, lba, data):
        if self.readonly:
            raise OSError("read-only disk")
        if not isinstance(data, (bytes, bytearray)) or len(data) % self.sector:
            raise ValueError("unaligned data")
        self.check(lba, len(data) // self.sector)
        if self.parent:
            return self.parent.write_blocks(self.start + lba, data)
        for off in range(0, len(data), 65536):
            chunk = data[off : off + 65536]
            n = len(chunk) // self.sector
            # Invalidate before submitting. A failed transfer can be partial.
            for k in self.fifo[:]:
                if lba <= k < lba + n:
                    self.fifo.remove(k)
                    del self.cache[k]
            self.request(1, lba, n, chunk)
            self.writes += 1
            lba += n

    def invalidate(self):
        if self.parent:
            return self.parent.invalidate()
        self.fifo.clear()
        self.cache.clear()

    def flush(self):
        if not self.online:
            raise OSError("disk offline")
        if self.parent:
            return self.parent.flush()
        if not self.readonly:
            self.request(4, 0, 0)

    def partition(self, index, start, count):
        self.check(start, count)
        p = Disk(self.controller, count, self.sector, self.readonly)
        p.parent, p.start, p.name = self, start, self.name + ("p" if self.name[-1:].isdigit() else "") + str(index)
        p.identifier = self.identifier + "/part%d" % index
        p.removable = self.removable
        p.physical = self.physical
        self.partitions.append(p)
        return p
