"""Portable policy tests, plus independent checks against real FAT32 images."""

from common import create, inspect, pathlib, tempfile, subprocess
import unittest, sys
from unittest.mock import patch
from types import SimpleNamespace
from kernel import acpi, pci, fat, devices
from kernel.dma import Pool
from kernel.binary import put, u
from kernel.vfs import VFS, RAMFS, normalize
from kernel.descriptors import Descriptors
from kernel.storage import trusted
from kernel.partitions import parse
from drivers.virtio import SplitQueue
from drivers.virtblk import VirtBlock
from drivers.ahci import AHCI
from volume import Raw


class LiveVolume(unittest.TestCase):
    def volume(self, allocate):
        from kernel.iso9660 import Archive
        self.data = bytes(range(251)) * 604
        self.index = b"test directory"
        disc = bytearray(128 * 2048)
        def record(name, lba, size):
            row = bytearray(34 + len(name))
            row[0] = len(row)
            put(row, 2, lba)
            put(row, 10, size)
            row[32] = len(name)
            row[33:33+len(name)] = name
            return row

        desc = bytearray(2048)
        desc[:7] = b"\x01CD001\x01"
        desc[40:48] = b"PYOS_260"
        put(desc, 80, 128)
        put(desc, 128, 2048, 2)
        root = record(b"APPS.BIN;1", 32, len(self.data)) + record(b"APPS.IDX;1", 24, 8 + len(self.index))
        desc[156:190] = record(b"", 20, len(root))
        for lba, content in ((16, desc), (20, root), (24, bytes(8)+self.index), (32, self.data)):
            disc[2048*lba:2048*lba+len(content)] = content
        return Archive(lambda lba, n: disc[2048*lba:2048*(lba+n)], allocate)

    def test_reads_and_eviction(self):
        blocks = [memoryview(bytearray(65536)), None]
        vol = self.volume(lambda: blocks.pop(0))
        vol.match(self.index)
        vol.validate({"file": (0, len(self.data))})
        self.assertEqual(vol.read(65000, 78000), self.data[65000:143000])
        self.assertEqual(vol.read(0, 400), self.data[:400])
        self.assertEqual(vol.read(34, 4096), self.data[34:4130])
        self.assertEqual(vol.hits, 1)
        self.assertEqual(len(vol.cache), 1)

    def test_batched_misses_and_partial_tail(self):
        for capacity in (0, 1, 3):
            slabs = [memoryview(bytearray(65536 * capacity))] if capacity else []
            vol = self.volume(lambda: slabs.pop() if slabs else None)
            vol.batch = 4
            self.assertEqual(vol.read(123, vol.size - 123), self.data[123:])
            self.assertEqual(vol.misses, 1)
            self.assertEqual(len(vol.cache), capacity)
            self.assertEqual(vol.read(vol.size - 50, 50), self.data[-50:])
            self.assertEqual(vol.read(0, vol.size), self.data)

    def test_batched_read_stops_at_cached_chunk(self):
        vol = self.volume(lambda: memoryview(bytearray(3 * 65536)))
        vol.batch = 4
        self.assertEqual(vol.read(65536, 1), self.data[65536:65537])
        self.assertEqual(vol.read(0, vol.size), self.data)
        self.assertEqual((vol.misses, vol.hits), (3, 1))

    def test_wrong_volume_and_short_reads(self):
        vol = self.volume(lambda: None)
        self.assertEqual(vol.read(22, 65550), self.data[22:65572])
        self.assertFalse(vol.cache)
        with self.assertRaises(ValueError):
            vol.match(b"X" * len(self.index))
        with self.assertRaises(ValueError):
            vol.validate({"file": (0, vol.size + 1)})
        with self.assertRaises(OSError):
            vol.read(vol.size, 1)
        with self.assertRaises(OSError):
            vol.read(-1, 1)
        vol.blocks = lambda lba, n: b""
        with self.assertRaises(OSError):
            vol.read(0, 80)


class Hardware(unittest.TestCase):
    def test_pci(self):
        cfg = bytearray(256)
        put(cfg, 16, 0x1001)
        put(cfg, 20, 0xFF004004)
        put(cfg, 24, 1)
        put(cfg, 28, 0x80000008)
        read = lambda i, n=4: u(cfg, i, n)
        self.assertEqual(
            pci.bars(read, 6), {0: ("port", 4096), 1: ("mmio", 0x1FF004000), 3: ("mmio", 0x80000000)}
        )
        with self.assertRaises(ValueError):
            pci.bars(read, 2)
        cfg[52] = 64
        cfg[64:66] = bytes((5, 80))
        cfg[80] = 9
        self.assertEqual(pci.capabilities(read), [(5, 64), (9, 80)])
        for cfg[81] in (64, 81, 4):
            with self.assertRaises(ValueError):
                pci.capabilities(read)
        d = SimpleNamespace(code=0x010601, vendor=0x1AF4, product=0x1042)
        self.assertTrue(AHCI.match(d) and VirtBlock.match(d))
        d.code = 0x010600
        d.product = 0x1041
        self.assertFalse(AHCI.match(d) or VirtBlock.match(d))

    def test_acpi(self):
        mem = bytearray(1024)

        def seal(a, n, idx=9):
            mem[a + idx] = 0
            mem[a + idx] = (-sum(mem[a : a + n])) & 255

        mem[:8] = b"RSD PTR "
        put(mem, 16, 128)
        seal(0, 20, 8)
        mem[128:132] = b"RSDT"
        put(mem, 132, 44)
        put(mem, 164, 256)
        put(mem, 168, 384)
        seal(128, 44)
        mem[256:260] = b"APIC"
        put(mem, 260, 52)
        put(mem, 292, 0xFEE00000)
        mem[300:308] = bytes((0, 8, 0, 7, 1, 0, 0, 0))
        seal(256, 52)
        mem[384:388] = b"MCFG"
        put(mem, 388, 60)
        put(mem, 428, 0xC0000000)
        mem[439] = 127
        seal(384, 60)
        read = lambda a, n: bytes(mem[a : a + n])
        info = acpi.parse(read, 0)
        self.assertEqual(info["cpus"], [7])
        self.assertEqual(info["ecam"], [(0xC0000000, 0, 127)])
        mem[301] = 0
        self.assertIn("checksum", acpi.parse(read, 0)["errors"][0])
        seal(256, 52)
        self.assertIn("MADT", acpi.parse(read, 0)["errors"][0])
        mem[8] ^= 1
        with self.assertRaises(ValueError):
            acpi.parse(read, 0)

    def test_ownership(self):
        r = devices.Resources()
        r.claim("a", "port", 65, 2)
        with self.assertRaises(OSError):
            r.claim("b", "port", 66, 8)
        with self.assertRaises(ValueError):
            r.claim("b", "port", 65535, 2)
        r.claim("a", "irq", 9, shared=True)
        r.claim("b", "irq", 9, shared=True)
        pool = Pool(r, 0x1000, 0x3000)
        for _ in range(250):
            self.assertEqual(pool.allocate("disk", 512), 4096)
            self.assertEqual(pool.allocate("disk", 8192, 8192), 8192)
            with self.assertRaises(MemoryError):
                pool.allocate("disk", 1)
            r.release("disk")
        with self.assertRaises(MemoryError):
            pool.allocate("a", 512, 512, 4095)
        with self.assertRaises(ValueError):
            pool.allocate("a", 1, 7)
        self.assertEqual(len(r.items), 3)

    def test_driver_lifecycle(self):
        r = devices.Registry(lambda *a: None)
        r.bus("pci")

        class Driver:
            name = "example"
            match = staticmethod(lambda d: d.kind == "disk")

            def __init__(self, d, r):
                self.d = d

            def start(self):
                r.resources.claim(self.d.name, "mmio", 4096, 512)
                if self.d.name == "bad":
                    raise OSError("probe")

            def stop(self):
                self.stopped = True

        r.register(Driver)
        with self.assertRaises(ValueError):
            r.register(Driver)
        for name, state in [("bad", "FAILED"), ("other", "UNBOUND"), ("good", "ACTIVE")]:
            d = r.add(devices.Device(name, "pci", "disk" if name != "other" else "input"))
            r.bind(d)
            self.assertEqual(d.state, state)
            if state != "ACTIVE":
                self.assertFalse(r.resources.items)
        with self.assertRaises(ValueError):
            r.add(d)
        obj = d.instance
        r.unbind(d)
        self.assertTrue(obj.stopped)
        self.assertFalse(r.resources.items)

    def test_timeout(self):
        with patch.dict(sys.modules, pyhal=SimpleNamespace(ticks_ms=iter([0, 1, 2, 3]).__next__)):
            with self.assertRaisesRegex(OSError, "timeout"):
                devices.wait(lambda: False, "test", 3)

    def test_queue(self):
        with self.assertRaises(ValueError):
            SplitQueue(7)
        q = SplitQueue(8)
        q.index = 65535
        b = q.descriptors([(0x100000000, 16, False), (4096, 512, True)])
        self.assertEqual((u(b, 0, 8), u(b, 12, 2), u(b, 14, 2), u(b, 28, 2)), (1 << 32, 1, 1, 2))
        with self.assertRaises(ValueError):
            q.descriptors([(1, 1, True)])
        for params in [(0, 0, 0), (1, 0, 1), (0, 1, 1), (0, 0, 513)]:
            with self.assertRaises(OSError):
                q.complete(*params, 512)
        q.complete(0, 0, 512, 512)
        self.assertFalse(q.busy)


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def medium(self, layout="gpt", fixtures=False):
        raw = Raw(create(self.root / (layout + ".img"), layout, fixtures=fixtures))
        self.addCleanup(raw.file.close)
        return raw

    def test_gpt(self):
        raw = self.medium()
        disk = raw.disk
        p = parse(disk)[0]
        self.assertEqual((disk.table, p.label, p.start, p.count), ("GPT", "PyOS data", 2048, 159744))
        with self.assertRaises(FileExistsError):
            create(raw.file.name)
        for lba in [1, 2, disk.count - 1, disk.count - 2]:
            data = disk.read_blocks(lba)
            disk.write_blocks(lba, data[:16] + bytes((data[16] ^ 1,)) + data[17:])
            with self.assertRaisesRegex(ValueError, "CRC"):
                parse(disk)
            disk.write_blocks(lba, data)

    def test_read_into(self):
        d = self.medium("blank").disk
        p = d.partition(1, 2, 129)
        payload = b"x" * 65536 + b"y" * 512
        p.write_blocks(0, payload)
        dest = bytearray(len(payload))
        self.assertEqual(p.read_into(0, dest), len(payload))
        self.assertEqual(dest, payload)
        with self.assertRaises(ValueError):
            p.read_into(1, dest)
        with self.assertRaises(ValueError):
            p.read_into(0, bytearray(19))

    def test_cache(self):
        d = self.medium("blank").disk
        p = d.partition(1, 10, 100)
        for i in range(35):
            p.read_blocks(i)
        self.assertEqual((len(d.cache), d.evictions), (32, 3))
        self.assertEqual(d.read_blocks(44), bytes(512))
        self.assertEqual(d.hits, 1)
        d.write_blocks(43, b"y" * 1024)
        self.assertEqual(p.read_blocks(34), b"y" * 512)
        p.invalidate()
        self.assertFalse(d.cache)

    def test_mbr(self):
        d = self.medium("mbr").disk
        p = parse(d)[0]
        self.assertEqual((d.table, p.kind, p.start), ("MBR", "0c", 2048))
        for lba, n in [(-1, 1), (p.count, 1), (p.count - 1, 2), (0, 0), (1, 9000)]:
            with self.assertRaises(ValueError):
                p.read_blocks(lba, n)
        with self.assertRaises(ValueError):
            p.write_blocks(0, b"x")
        p.readonly = True
        with self.assertRaises(OSError):
            p.write_blocks(0, bytes(512))
        b = bytearray(d.read_blocks(0))
        b[462:478] = b[446:462]
        d.write_blocks(0, b)
        with self.assertRaisesRegex(ValueError, "overlap"):
            parse(d)
        put(b, 462 + 8, d.count)
        d.write_blocks(0, b)
        with self.assertRaisesRegex(ValueError, "bounds"):
            parse(d)

    def test_bad_volume(self):
        with self.assertRaises(ValueError):
            fat.FAT(self.medium("malformed").disk)
        d = self.medium("volume").disk
        v = fat.FAT(d)
        put(v.table, 8, 2)
        with self.assertRaisesRegex(OSError, "cyclic"):
            v.chain(2)
        d.write_blocks(v.res, bytes(512))
        with self.assertRaisesRegex(ValueError, "mirrors"):
            fat.FAT(d)

    def test_lfn(self):
        name = "sample long name.txt"
        rec = fat.records(name, set())
        alias = rec[-1][:11]
        self.assertEqual(fat.longname(rec[:-1], alias), name)
        rec[0][13] ^= 1
        self.assertIsNone(fat.longname(rec[:-1], alias))
        for n in ("x.", "x?", "a:b", "x" * 256):
            with self.assertRaises(ValueError):
                fat.records(n, set())

    def test_files(self):
        raw = self.medium(fixtures=True)
        p = parse(raw.disk)[0]
        v = fat.FAT(p)
        self.assertTrue(trusted(v))
        self.assertEqual(v.readbytes("/user/fragment.bin"), b"A" * 512 + b"B" * 512)
        v.write("/PYOS.CFG", "mount=/home")
        self.assertFalse(trusted(v))
        start = v.free
        v.mkdir("/user/sub")
        for i in range(36):
            v.write("/user/sub/new long name %d" % i, "x" * 1600)
        self.assertEqual(len(v.listdir("/user/sub")), 36)
        self.assertLess(v.free, start - 144)
        for i in range(36):
            v.remove("/user/sub/new long name %d" % i)
        v.remove("/user/sub", True)
        self.assertEqual(v.free, start)
        inspect(pathlib.Path(raw.file.name), files={"PYOS.CFG": b"mount=/home"})

    def test_rollback(self):
        raw = self.medium()
        p = parse(raw.disk)[0]
        v = fat.FAT(p)
        v.write("/user/a", "original")
        free = v.free
        raw.fail = p.start + v.info
        with self.assertRaisesRegex(OSError, "injected"):
            v.write("/user/a", "new" * 2000)
        self.assertEqual(fat.FAT(p).free, free)
        self.assertEqual(v.read("/user/a"), "original")
        with self.assertRaises(OSError):
            fat.FAT(p, True).write("/user/a", "x")
        inspect(pathlib.Path(raw.file.name), files={"user/a": b"original"})

    def test_descriptors(self):
        f = VFS()
        disk = self.medium("volume").disk
        f.mkdir("/mnt")
        f.mkdir("/mnt2")
        f.mount("/mnt", fat.FAT(disk))
        self.assertEqual(f.resolve("/mnt2")[0].kind, "ramfs")
        self.assertEqual(normalize("../user/./a", "/mnt/user"), "/mnt/user/a")
        with self.assertRaises(ValueError):
            normalize("/bad\0")
        t = Descriptors(f, None)
        a = t.open("/mnt/user/file", "w+")
        t.lseek(a, 2)
        t.write(a, b"123")
        t.lseek(a, 0)
        b = t.dup(a)
        self.assertEqual(t.read(b, 3), b"\0\0" + b"1")
        self.assertEqual(t.read(a, 2), b"23")
        t.close(a)
        with self.assertRaises(OSError):
            f.unmount("/mnt")
        t.close(b)
        with self.assertRaises(OSError):
            t.close(b)
        for _ in range(100):
            t.close(t.open("/mnt/user/file"))
        self.assertEqual(len(t.table), 3)
        self.assertFalse(f.refs)
        f.mount("/mnt/user", RAMFS())
        with self.assertRaises(OSError):
            f.unmount("/mnt")
        self.assertTrue(disk.busy())
