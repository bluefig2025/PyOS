"""Independent host-side format, parser, archive, and signing checks."""

from common import *
import sys, zipfile, os
from kernel.ext2 import Ext2, format_empty
from kernel.vfs import VFS
from ext2_check import FileDisk
from tools.repository import build

sys.path.insert(0, str(ROOT / "runtime/apps"))
import pypkg, archives, unitfiles


def refuse(fn, *args):
    try:
        fn(*args)
    except (OSError, ValueError):
        return
    raise AssertionError((fn, args))


with tempfile.TemporaryDirectory() as folder:
    tmp = pathlib.Path(folder)
    path = tmp / "new.img"
    with path.open("xb") as f:
        f.truncate(20 << 20)
    target = FileDisk(path)
    disk = target.disk
    format_empty(disk, os.urandom(16))
    f = VFS()
    f.mkdir("/mnt")
    disk.name = "vda"
    f.disks = {"vda": disk}
    f.attach("vda", "/mnt", True)
    writes = disk.writes
    refuse(f.write, "/mnt/no", "x")
    refuse(f.mounts["/mnt"].mkdir, "/no")
    f.unmount("/mnt")
    assert disk.writes == writes
    f.attach("vda", "/mnt")
    f.write("/mnt/first", "abc")
    f.link("/mnt/first", "/mnt/second")
    f.unmount("/mnt")
    assert Ext2(disk).read("/second") == "abc"
    fs = Ext2(disk)
    addr = fs.pointer(fs.inode(2).raw(), 0) * fs.size
    b, off = fs.location(fs.node("/first").ino)
    for pos, value in [
        (1024 + 56, b"\0\0"),
        (1024 + 24, b"\xff"),
        (1024 + 4, b"\xff" * 4),
        (1024 + 96, b"\xff"),
        (4096, b"\xff" * 4),
        (addr + 4, b"\0\0"),
        (b * 4096 + off + 40, b"\xff" * 4),
    ]:
        file = target.handle
        file.seek(pos)
        old = file.read(len(value))
        file.seek(pos)
        file.write(value)
        file.flush()
        disk.invalidate()
        refuse(Ext2, disk, False)
        file.seek(pos)
        file.write(old)
        file.flush()
        disk.invalidate()
    assert Ext2(disk, False).check()
    print("PASS mount, read-only, unmount, links, seven corruptions")
    for suffix in (".zip", ".tar", ".tar.gz", ".tar.xz", ".tar.bz2"):
        source = tmp / "sample"
        source.write_text("archive test")
        os.utime(source, (0, 0))
        out = tmp / ("sample" + suffix)
        archives.create(str(out), str(source))
        dest = tmp / ("output" + suffix)
        assert list(archives.members(out, dest)) == [("sample", 12)]
        assert (dest / "sample").read_bytes() == source.read_bytes()
    bad = tmp / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../danger", b"bad")
    refuse(list, archives.members(bad, tmp / "bad"))
    assert not (tmp / "danger").exists()
    print("PASS five archive formats and traversal refusal")
    build(tmp)
    pypkg.ROOT = str(tmp) + "/"
    repo = pypkg.index()
    assert pypkg.plan(repo, {}, "pycoreutils") == ["pygrep", "pycoreutils"]
    repo["pygrep"]["depends"] = ["pycoreutils"]
    refuse(pypkg.plan, repo, {}, "pycoreutils")
    refuse(pypkg.simple, "../../bad")
    (tmp / "index.json").write_bytes(b"{}")
    refuse(pypkg.index)
    print("PASS signed repository, modification and dependency cycles")
    parse = unitfiles.parse
    root = parse("root.target", "[Unit]\nWants=optional.service\nAfter=optional.service")
    assert unitfiles.plan({"root.target": root}, "root.target") == ["root.target"]
    refuse(parse, "x.service", "[Service]\nExecStart=/bin/true\nUser=unknown")
    refuse(parse, "x.service", "[Service]\nExecStart=/bin/true\nProtectSystem=true")
    print("PASS optional units and unsupported directive rejection")
