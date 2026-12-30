"""Early userspace root selection and the live installer storage backend."""

from kernel.binary import put, u
from kernel.ext2 import Ext2, format_empty, require
from kernel.partitions import crc32, guid, parse
from kernel.fat import FAT
from kernel.vfs import RAMFS

BASE = "/var/lib/pyos/base.bin"
ROOT_DIRS = "bin boot dev etc home home/user lib lib64 media mnt opt proc root run sbin srv sys tmp usr usr/bin usr/include usr/lib usr/libexec usr/local usr/sbin usr/share users users/root var var/cache var/lib var/lib/pyos var/lib/pyinit var/log var/spool var/tmp etc/pyinit etc/pyinit/system".split()


def partition(d, esp_size):
    from kernel.elf import entropy

    m = bytearray(512)
    m[450] = 238
    put(m, 454, 1)
    put(m, 458, d.count - 1)
    m[510:] = b"\x55\xaa"
    entries = bytearray(16384)
    start = 2048 + esp_size
    for i, (kind, label, first, last) in enumerate(
        (
            ("28732ac11ff8d211ba4b00a0c93ec93b", "PyOS EFI", 2048, start - 1),
            ("af3dc60f838472478e793d69d8477de4", "PyOS root", start, d.count - 2049),
        )
    ):
        k = i * 128
        entries[k : k + 32] = bytes.fromhex(kind) + entropy(16)
        put(entries, k + 32, first, 8)
        put(entries, k + 40, last, 8)
        for j, c in enumerate(label):
            put(entries, k + 56 + 2 * j, ord(c), 2)
    h = bytearray(512)
    h[:8] = b"EFI PART"
    h[56:72] = entropy(16)
    for i, v in ((8, 65536), (12, 92), (80, 128), (84, 128), (88, crc32(entries))):
        put(h, i, v)
    for a, b, t in ((d.count - 1, 1, d.count - 33), (1, d.count - 1, 2)):
        for i, v in ((24, a), (32, b), (40, 34), (48, d.count - 34), (72, t)):
            put(h, i, v, 8)
        put(h, 16, 0)
        put(h, 16, crc32(h[:92]))
        d.write_blocks(t, entries)
        d.write_blocks(a, h)
    d.write_blocks(0, m)
    d.flush()
    return parse(d)


def blank(d):
    require(
        not d.readonly
        and not d.parent
        and not d.busy()
        and not d.table
        and d.sector == 512
        and d.driver == "virtio-blk",
        "requires an unused VirtIO disk",
    )
    require(8 << 20 <= d.capacity() <= 4 << 30, "disk size outside test range")
    for i in range(0, d.count, 512):
        buf = d.read_blocks(i, min(512, d.count - i))
        require(buf == bytes(len(buf)), "refusing nonblank target")


def install(c, name, progress):
    for message in steps(c, name):
        progress(message)


def steps(c, name):
    import pyhal
    from kernel import elf, accounts

    live = elf.optical
    c.fs.install_done = False
    require(
        live and hasattr(live, "esp") and not getattr(c.fs, "installed", False), "boot the live ISO"
    )
    d = c.fs.disks[name]
    start, length = live.esp
    require(
        length == 64 << 20 and d.capacity() >= length + live.size + (128 << 20),
        f"need at least {((length + live.size - 1) >> 20) + 129} MiB",
    )
    yield ("Checking blank /dev/" + name)
    blank(d)
    esp, root = partition(d, length // 512)
    c.fs.disks.update({esp.name: esp, root.name: root})
    yield ("Formatting ext2 " + root.name)
    format_empty(root, elf.entropy(16))
    vol = Ext2(root, False)
    for p in ROOT_DIRS:
        vol.mkdir("/" + p)
    for path in ("/root", "/users/root", "/home/user"):
        vol.node(path).mode = 0o700
    vol.node("/home/user").uid = vol.node("/home/user").gid = 1000
    vol.node("/var/tmp").mode = 0o1777
    for key in ("passwd", "group"):
        vol.writebytes("/etc/" + key, accounts.database("/etc/" + key))
    vol.writebytes("/sbin/init", c.fs.readbytes("/sbin/init"))
    vol.node("/sbin/init").mode = 0o755
    vol.write("/etc/hostname", c.env.get("HOSTNAME", "pyos") + "\n")
    vol.write("/etc/machine-id", elf.entropy(16).hex() + "\n")
    vol.write("/etc/shells", "/bin/sh\n")
    vol.write("/etc/issue", "PyOS 26.0\n")
    vol.write("/etc/motd", "Welcome to PyOS 26.0\n")
    vol.write("/etc/timezone", "UTC\n")
    vol.write(
        "/etc/fstab",
        f"UUID={vol.uuid} / ext2 defaults 0 1\nproc /proc procfs ro 0 0\nsys /sys sysfs ro 0 0\ndev /dev devfs ro 0 0\ntmpfs /tmp tmpfs defaults 0 0\ntmpfs /run tmpfs defaults 0 0\n",
    )
    vol.write("/etc/pyinit/default.target", "graphical.target\n")
    vol.write("/etc/mtab", "")
    vol.writebytes("/var/lib/pyos/index", pyhal.app(0, 8, u(pyhal.app(0, 0, 8), 0, 8)))
    vol.node("/var/lib/pyos").mode = 0o700
    vol.writebytes(BASE, b"")
    node = vol.node(BASE)
    for off in range(0, live.size, 131072):
        if not off % (4 << 20):
            yield ("System files %d / %d MiB" % (off >> 20, live.size >> 20))
        vol.change(vol._write, node, off, live.read(off, min(131072, live.size - off)))
    node.mode = 0o400
    vol.sync()
    yield ("Validating root filesystem")
    vol.check()
    require(node.size == live.size and vol.data(node, 0, 4096) == live.read(0, 4096))
    yield ("Installing EFI loader and PyKernel")
    for off in range(0, length, 65536):
        esp.write_blocks(off // 512, live.blocks(start + off // 2048, 32))
    fat = FAT(esp)
    config = ("root=PARTUUID=" + root.uid + " rootfstype=ext2 rw").encode()
    fat.writebytes("/apps.pack", len(config).to_bytes(8, "little") + config)
    fat.remove("/apps.idx")
    fat.sync()
    d.flush()
    c.fs.install_done = True
    yield ("Installed PyOS 26.0 root=PARTUUID=" + root.uid)


def select(f, source):
    matches = []
    for d in f.disks.values():
        if d.table in ("GPT", "MBR", "invalid"):
            continue
        if source.startswith("UUID="):
            try:
                match = Ext2(d).uuid == source[5:].lower()
            except (ValueError, OSError):
                continue
        elif source.startswith("PARTUUID="):
            match = bool(getattr(d, "uid", "")) and d.uid == source[9:].lower()
        else:
            match = source == "/dev/" + d.name
        if match:
            matches.append(d)
    require(len(matches) == 1, "missing or ambiguous root " + source)
    return matches[0]


def switch(c):
    import pyhal, json
    from kernel import elf, accounts

    f = c.fs
    if pyhal.app(7) or not elf.available() or pyhal.app(0, 0, 5) != b"root=":
        return
    args = pyhal.app(0, 0, 8)  # configuration is length-prefixed by the EFI file
    config = bytes(args)
    for i in range(8, 256):
        try:
            config += pyhal.app(0, i, 1)
        except (ValueError, OSError):
            break
    source, kind, access = config.decode().split()
    require(kind == "rootfstype=ext2" and access in ("ro", "rw"), "unsupported root options")
    require(source.startswith("root="))
    d = select(f, source[5:])
    root = Ext2(d)
    lines = [
        line.split()
        for line in root.read("/etc/fstab").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    require(sum(row[1] == "/" for row in lines) == 1)
    tmp = {}
    for src, path, typ, opt, freq, order in lines:
        flags = set(opt.split(","))
        require(
            flags <= set(("defaults", "ro", "rw", "sync", "noauto", "nofail"))
            and not {"ro", "rw"} <= flags,
            "unsupported fstab options",
        )
        if path == "/":
            require(
                typ == "ext2" and select(f, src) is d and "noauto" not in flags,
                "fstab root mismatch",
            )
            access = "ro" if "ro" in flags else access
            synchronous = "sync" in flags
        elif "noauto" in flags:
            continue
        elif path in ("/run", "/tmp") and typ == "tmpfs":
            v = RAMFS()
            if path == "/tmp":
                v.node("/").mode = 0o1777
            v.ro = "ro" in flags
            tmp[path] = v
        elif path in ("/proc", "/sys", "/dev"):
            require(typ == f.mounts[path].kind and "rw" not in flags)
        else:
            require("nofail" in flags, "unsupported fstab mount " + path)
    require(set(tmp) == {"/tmp", "/run"})
    root = Ext2(d, access == "ro")
    root.synchronous = synchronous
    require(root.node("/var/lib/pyos/index").size < 1048576)
    index = json.loads(root.read("/var/lib/pyos/index"))
    base = root.node(BASE)
    elf.index_files(index, base.size)
    require(not f.refs and not f.persistent, "early root busy")
    for path in ROOT_DIRS:
        require(root.node("/" + path).directory)
    f.mounts.update(tmp)
    f.mounts["/"] = root
    f.installed = True
    accounts.restore(root)
    d.mount = "/"
    d.fstype = "ext2"
    c.env["HOSTNAME"] = root.read("/etc/hostname").strip()
    c.log.log("INFO", "Switched root /dev/" + d.name + " ext2 " + access + " UUID=" + root.uuid)


def register(c):
    from kernel import elf

    def installer(args, c):
        if len(args) != 2 or args[1] != "--confirm-blank" or not args[0].startswith("/dev/"):
            raise ValueError("pyinstall /dev/vdX --confirm-blank (blank VirtIO target only)")
        install(c, args[0][5:], lambda msg: c.stdout.write(msg + "\n"))

    def utility(name):
        def call(args, c):
            if name == "mkfs.ext2":
                if len(args) != 2 or args[1] != "--confirm-blank":
                    raise ValueError("requires --confirm-blank")
            elif len(args) != 1:
                raise ValueError(name + " /dev/DEVICE")
            d = c.fs.disks[args[0].removeprefix("/dev/")]
            if name == "mkfs.ext2":
                blank(d)
                format_empty(d, elf.entropy(16))
            vol = c.fs.mounts.get(d.mount) or Ext2(d)
            require(vol.kind == "ext2")
            if name == "fsck.ext2":
                c.stdout.write("Checked %d inodes, %d blocks\n" % vol.check())
            c.stdout.write(
                "ext2 UUID=%s block=%d bytes=%d free=%d features=filetype ro_compat=%x\n"
                % (vol.uuid, vol.size, *vol.capacity(), u(vol.superblock(), 100))
            )

        return call

    c.commands["pyinstall"] = installer
    for name in ("fsck.ext2", "mkfs.ext2", "tune2fs", "dumpe2fs"):
        c.commands[name] = utility(name)


def archive_reader(root, base):
    """Read only the sealed base archive through the existing 64 KiB cache."""
    import pyhal
    from kernel.iso9660 import Archive

    class Installed(Archive):
        def __init__(self):
            self.size = base.size
            self.start = 0
            self.cache = {}
            self.free = []
            self.allocate = lambda: pyhal.app(8)
            self.hits = self.misses = self.io_ms = self.slowest_ms = 0
            self.clock = pyhal.ticks_ms

        def blocks(self, lba, n):
            offset = lba * 2048
            return root.data(base, offset, n * 2048).ljust(n * 2048, b"\0")

    return Installed().read
