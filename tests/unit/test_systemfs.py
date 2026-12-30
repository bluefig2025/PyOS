import unittest
from kernel.vfs import VFS
from kernel.systemfs import SystemFS
from kernel.descriptors import Descriptors


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.reads = []

        def read(start, size):
            self.reads.append((start, size))
            return b"ELFtext"[start : start + size]

        self.system = SystemFS(
            {"/bin/demo": (0, 3), "/usr/bin/demo": (0, 3), "/etc/info": (3, 4)},
            {
                "/": {"etc", "usr", "bin"},
                "/etc": {"info"},
                "/bin": {"demo"},
                "/usr": {"bin"},
                "/usr/bin": {"demo"},
            },
            read,
        )
        f = self.fs = VFS()
        for path in ("/etc", "/bin", "/tmp"):
            f.mkdir(path)
        f.virtual("/etc/live", lambda: "live")
        f.install_system(self.system)

    def test_merged_tree(self):
        f = self.fs
        self.assertEqual(f.listdir("/"), ["bin", "etc", "tmp", "usr"])
        self.assertEqual(f.listdir("/etc"), ["info", "live"])
        self.assertEqual(f.listdir("/usr/bin"), ["demo"])
        self.assertEqual(f.stat("/usr/bin/demo")["mode"], 0o555)
        self.assertEqual(f.stat("/etc/info")["mode"], 0o444)
        self.assertEqual(f.stat("/etc/live")["mode"], 0o444)
        self.assertEqual(self.system.capacity(), (7, 0))
        self.assertEqual(self.reads, [])
        f.chdir("/usr/bin")
        self.assertEqual(f.read("demo"), "ELF")
        self.assertEqual(f.read("../../etc/live"), "live")
        f.write("/bin/local.py", "test")
        self.assertEqual(f.listdir("/bin"), ["demo", "local.py"])

    def test_extent_and_eof(self):
        d = Descriptors(self.fs, None)
        fd = d.open("/usr/bin/demo")
        d.lseek(fd, 1)
        self.assertEqual(d.read(fd, 512), b"LF")
        self.assertEqual(d.read(fd, 10), b"")
        self.assertEqual(self.reads, [(1, 2)])
        d.close(fd)
        with self.assertRaises(OSError):
            self.fs.read_range("/bin/demo", -1, 2)

    def test_protection(self):
        f = self.fs
        f.write("/tmp/a", "ok")
        for path in ("/etc/info", "/bin/demo", "/usr/bin/demo"):
            for op in (
                lambda: f.write(path, "bad"),
                lambda: f.remove(path),
                lambda: f.link("/tmp/a", path),
                lambda: f.move("/tmp/a", path),
                lambda: f.move(path, "/tmp/a"),
            ):
                with self.assertRaises(OSError):
                    op()
        with self.assertRaises(OSError):
            f.mkdir("/usr/extra")
        self.assertEqual(f.read("/tmp/a"), "ok")
        self.assertEqual(f.read("/etc/info"), "text")
