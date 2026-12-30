from common import *
from kernel.ext2 import Ext2
from kernel.block import Disk


class FileDisk:
    name = "file"

    def __init__(self, path):
        self.handle = path.open("r+b")
        self.disk = Disk(self, path.stat().st_size // 512, 512)

    def request(self, op, lba, n, data):
        self.handle.seek(lba * 512)
        if op == 0:
            return self.handle.read(n * 512)
        if op == 1:
            return self.handle.write(data)
        if op == 4:
            return self.handle.flush()
        raise ValueError(op)


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def check(tmp, size):
    path = tmp / "ext.img"
    with path.open("wb") as f:
        f.truncate(40 << 20)
    run("mke2fs", "-q", "-t", "ext2", "-b", str(size), path)
    run("debugfs", "-w", "-R", "write /etc/hostname linux", path)
    disk = FileDisk(path).disk
    fs = Ext2(disk)
    assert fs.readbytes("/linux") == pathlib.Path("/etc/hostname").read_bytes()
    assert "lost+found" in fs.listdir("/")
    assert not disk.writes
    print("PASS Linux ext2 read", size, fs.uuid)
    exercise(disk, path)
    from kernel.ext2 import format_empty

    format_empty(disk, bytes(range(16)), size)
    exercise(disk, path)
    print("PASS PyOS mkfs", size)


def exercise(disk, path):
    fs = Ext2(disk, False)
    fs.mkdir("/a")
    fs.writebytes("/a/x", b"abc" * 405678)
    fs.write_range("/a/x", 8 << 20, b"end")
    fs.node("/a/x").uid = 1234
    fs.node("/a/x").gid = 4321
    fs.node("/a/x").mode = 0o640
    fs.link("/a/x", "/link")
    fs.symlink("/link", "/sym")
    fs.mkdir("/b")
    fs.move("/a", "/b/new")
    fs.remove("/b/new/x")
    fs.remove("/b/new", True)
    fs.sync()
    fs = Ext2(disk, False)
    assert fs.read_range("/link", (8 << 20) - 1, 10) == b"\0end"
    assert fs.node("/sym").target == "/link"
    assert (fs.node("/link").mode, fs.node("/link").uid, fs.node("/link").gid) == (
        0o640,
        1234,
        4321,
    )
    fs.truncate("/link", 5)
    fs.sync()
    assert run("debugfs", "-R", "cat /link", path) == b"abcab"
    subprocess.run(["e2fsck", "-fn", path], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        for size in (1024, 2048, 4096):
            check(pathlib.Path(tmp), size)
