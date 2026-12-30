"""Opt-in NVM Express. One namespace, one outstanding command, polled completions."""

import struct
import pyhal
from kernel.block import Disk
from kernel.devices import wait
from kernel.dma import Buffer


class Queue:
    def __init__(self, host, qid):
        self.host, self.qid = host, qid
        self.sq, self.cq = host.page(), host.page()
        self.tail = self.head = self.cid = 0
        self.phase = 1
        self.door = 4096 + 2 * qid * host.stride

    def issue(self, opcode, ns=0, addr=0, a=0, b=0, c=0):
        host = self.host
        if not host.online:
            raise OSError("NVMe offline")
        self.cid = (self.cid + 1) & 65535
        cmd = struct.pack("<IIQQQQ6I", opcode | self.cid << 16, ns, 0, 0, addr, 0, a, b, c, 0, 0, 0)
        self.sq.write(64 * self.tail, cmd)
        self.tail = (self.tail + 1) % host.depth
        pyhal.fence()
        host.reg(self.door, self.tail)
        ptr = 16 * self.head

        def complete():
            if host.reg(28) & 2:
                raise OSError("NVMe controller fatal status")
            return self.cq.read(ptr + 14, 1)[0] & 1 == self.phase

        try:
            wait(complete, "NVMe command", host.timeout)
            pyhal.fence()
            result, _, head, qid, cid, status = struct.unpack("<IIHHHH", self.cq.read(ptr, 16))
            if cid != self.cid or qid != self.qid or head != self.tail:
                raise OSError("NVMe completion mismatch")
        except Exception:
            # A timed-out command may still own the DMA page.
            host.online = False
            raise
        self.head = (self.head + 1) % host.depth
        if self.head == 0:
            self.phase ^= 1
        host.reg(self.door + host.stride, self.head)
        if status & 0xFFE:
            raise OSError("NVMe opcode=%x status=%x" % (opcode, status >> 1))
        return result


class NVMe:
    name = "nvme"

    @staticmethod
    def match(d):
        return d.code == 0x010802

    def __init__(self, d, r):
        self.d, self.r = d, r
        self.disks = []
        self.online = self.enabled = False

    def page(self):
        return Buffer(self.r, self.d.name, 4096)

    def reg(self, off, *v):
        if off < 0 or off > 8188 or off % 4:
            raise ValueError("NVMe register bounds")
        return pyhal.reg(self.base + off, 4, *v)

    def disable(self):
        self.reg(20, self.reg(20) & ~1)
        wait(lambda: not self.reg(28) & 1, "NVMe disable", self.timeout)

    def start(self):
        kind, addr = self.d.bars[0]
        if kind != "mmio" or not addr or addr & 4095:
            raise ValueError("NVMe BAR")
        self.r.resources.claim(self.d.name, "mmio", addr, 8192)
        self.base = pyhal.iomap(addr, 8192)
        self.d.config(4, 2, self.d.command | 0x402)
        low, high = self.reg(0), self.reg(4)
        self.stride = 4 << (high & 15)
        self.depth = min(32, 1 + (low & 65535))
        self.timeout = max(1500, (low >> 24) * 500)
        if not high & 32 or high & 0xF0000 or self.stride > 1024 or self.depth < 2:
            raise ValueError("NVMe requires NVM, 4K pages and bounded doorbells")
        self.disable()
        self.d.config(4, 2, self.d.command | 0x406)
        self.reg(12, 0xFFFFFFFF)
        admin, self.io = Queue(self, 0), Queue(self, 1)
        self.buf = self.page()
        self.reg(36, (self.depth - 1) * 0x10001)
        for offset, queue in ((40, admin.sq), (48, admin.cq)):
            self.reg(offset, queue.base & 0xFFFFFFFF)
            self.reg(offset + 4, queue.base >> 32)
        self.enabled = True
        self.reg(20, 1 | 6 << 16 | 4 << 20)
        wait(lambda: self.reg(28) & 1, "NVMe enable", self.timeout)
        self.online = True
        admin.issue(6, 0, self.buf.base, 1)
        serial = self.buf.read(4, 20).strip(b" \0")
        self.model = self.buf.read(24, 40).strip(b" \0").decode("ascii", "replace")
        # Only the named QEMU scratch fixture accepts writes. Firmware menu
        # selection alone never enables writes to physical namespaces.
        self.readonly = not (
            self.r.flags & 16384
            and self.d.vendor == 0x1B36
            and self.d.product == 0x10
            and serial == b"PYOS-DISPOSABLE"
        )
        admin.issue(6, 1, self.buf.base)
        ns = self.buf.read(0, 192)
        count = int.from_bytes(ns[:8], "little")
        index = ns[26] & 15
        if not count or index > ns[25] or ns[26] & 0xF0 or ns[29] & 7:
            raise ValueError("NVMe namespace 1 format")
        meta, shift, _ = struct.unpack_from("<HBB", ns, 128 + 4 * index)
        if meta or shift not in (9, 10, 11, 12):
            raise ValueError("NVMe unsupported block or metadata")
        self.sector = 1 << shift
        admin.issue(9, a=7, b=0)
        size = 1 | (self.depth - 1) << 16
        admin.issue(5, addr=self.io.cq.base, a=size, b=1)
        admin.issue(1, addr=self.io.sq.base, a=size, b=1 | 1 << 16)
        self.disks = [Disk(self, count, self.sector, self.readonly)]
        self.r.log("INFO", "NVMe " + self.model + " namespace 1")

    def request(self, op, lba, n, data):
        if op == 4:
            if not self.readonly:
                self.io.issue(0, 1)
            return
        if op not in (0, 1) or (op and self.readonly):
            raise OSError("NVMe operation denied")
        self.disks[0].check(lba, n)
        if op and len(data) != n * self.sector:
            raise ValueError("NVMe size")
        parts = []
        for i in range(0, n, 4096 // self.sector):
            blocks = min(n - i, 4096 // self.sector)
            length = blocks * self.sector
            if op:
                self.buf.write(0, data[i * self.sector : i * self.sector + length])
            self.io.issue(
                1 if op else 2,
                1,
                self.buf.base,
                (lba + i) & 0xFFFFFFFF,
                (lba + i) >> 32,
                blocks - 1,
            )
            if not op:
                parts.append(self.buf.read(0, length))
        if not op:
            return b"".join(parts)

    def quiesce(self):
        self.online = False
        if self.enabled:
            self.disable()
            self.enabled = False
        self.d.config(4, 2, self.d.command & ~4)

    def stop(self):
        if any(d.busy() for d in self.disks):
            raise OSError("busy disk")
        self.quiesce()
