"""Exercise PCI, DMA and storage using real virtual hardware on disposable media."""

from common import *
import re


def inline(g, s, expect=None):
    cmd = (
        'kpython -c "from kernel.main import context as c; import pyhal as h; f=c.fs; r=c.hw; ' + s + '"'
    )
    assert len(cmd) < 510
    output = g.cmd(cmd, expect)
    if not expect:
        assert "Traceback" not in output, output
    return output.splitlines()[1:-1]


def compare(g):
    listing = g.cmd("lspci -v")

    def visit(bus):
        for d in bus["devices"]:
            ident = "%02x:%02x.%d %04x:%04x" % (
                d["bus"],
                d["slot"],
                d["function"],
                d["id"]["vendor"],
                d["id"]["device"],
            )
            g.contains(listing, ident)
            if "pci_bridge" in d:
                visit(d["pci_bridge"])

    for bus in g.qcmd("query-pci"):
        visit(bus)
    for name, expect in [("tables", "APIC"), ("ecam", "255"), ("errors", "[]")]:
        g.cmd("cat /sys/firmware/acpi/" + name, expect)
    g.contains(listing, "class=010601")
    g.contains(listing, "caps=[")
    print(listing[:1400], flush=True)


def raw(root, bus):
    path = create(root / (bus + ".img"), "blank")
    other = create(root / (bus + "-other.img"), "blank")
    for i, p in enumerate([path, other]):
        with p.open("r+b") as f:
            f.write(b"PYOS-RAW" + bytes([65 + i]))
    disks = [(bus, path, False), (bus, other, bus == "virtio")]
    for boot in range(2):
        start = time.monotonic()
        with Guest(disks=disks, label=bus + str(boot), bridge=bus == "virtio") as g:
            print("Boot seconds", bus, round(time.monotonic() - start, 3), flush=True)
            if not boot:
                compare(g)
            if bus == "virtio":
                g.cmd("lspci", "01:00.0 1af4:1042")
            select = (
                "d=next(x for x in f.disks.values() if not x.parent and x.driver=='"
                + ("ahci" if bus == "ahci" else "virtio-blk")
                + "' and x.read_blocks(0)[:9]==b'PYOS-RAWA'); "
            )
            inline(g, select + "print(d.count,d.sector,d.readonly)", "163840 512 False")
            if boot:
                inline(g, select + "print(d.read_blocks(99)==b'P'*512)", "\nTrue\n")
            else:
                print(g.cmd("cat /sys/kernel/timing"))
                print(g.cmd("cat /proc/dma"))
                inline(
                    g,
                    select + "buf=bytearray(512); print(d.read_into(0,buf),buf[:9]==b'PYOS-RAWA')",
                    "512 True",
                )
                inline(g, "print(h.physical(1<<48,1))", "invalid hardware range")
                inline(g, select + "print(d.read_blocks(d.count))", "block bounds")
                inline(
                    g,
                    select + "d.write_blocks(99,b'P'*512); d.flush(); print(d.read_blocks(99)[:8])",
                    "PPPPPPPP",
                )
                if bus == "virtio":
                    inline(g, select + "print(d.controller.features,d.controller.q.index)")
                    inline(
                        g,
                        "d=next(x for x in f.disks.values() if not x.parent and x.read_blocks(0)[:9]==b'PYOS-RAWB'); d.write_blocks(0,bytes(512))",
                        "read-only disk",
                    )
                else:
                    inline(g, "print(f.disks['sdb'].read_blocks(0)[:9])", "PYOS-RAWB")
                for op in ("write", "read"):
                    call = (
                        "d.write_blocks(256+128*i,data)"
                        if op == "write"
                        else "d.read_blocks(256+128*i,128)==data"
                    )
                    result = inline(
                        g,
                        select
                        + "data=b'Z'*65536; t=h.ticks_ms(); values=["
                        + call
                        + " for i in range(256)]; d.flush(); print(h.ticks_ms()-t,values.count(False),d.reads,d.writes)",
                    )
                    print(bus, op, "16 MiB ms, mismatches, reads, writes", result, flush=True)
                    assert result[0].split()[1] == "0"
                irqs = g.cmd("cat /proc/interrupts")
                print(irqs)
                if bus == "ahci":
                    assert re.search(r"vector=64 count=[1-9]", irqs)
                else:
                    inline(
                        g,
                        select + "print(bool(d.controller.features & (1<<32)),d.controller.q.busy)",
                        "True False",
                    )
            g.power("shutdown")
        with path.open("rb") as f:
            f.seek(99 * 512)
            assert f.read(512) == b"P" * 512
            f.seek(256 * 512)
            assert f.read(16 << 20) == b"Z" * (16 << 20)
        print("PASS", bus, "host byte checks boot", boot, flush=True)


def files(root):
    vol = create(root / "main.img", "mbr", fixtures=True)
    ro = create(root / "ro.img", "volume")
    bad = create(root / "bad.img", "malformed")
    # Corrupt both GPT header CRCs of a new disposable image.
    gpt = create(root / "bad-gpt.img")
    with gpt.open("r+b") as file:
        file.seek(528)
        c = file.read(1)[0]
        file.seek(528)
        file.write(bytes([c ^ 1]))
        file.seek(-496, 2)
        value = file.read(1)[0]
        file.seek(-496, 2)
        file.write(bytes([value ^ 1]))
    disks = [("ahci", vol, False), ("virtio", ro, True), ("virtio", bad, False), ("virtio", gpt, False)]
    # Only the SATA fixture is marked for automatic mounting.
    with ro.open("r+b") as file:
        file.seek(71)
        file.write(b"READONLY   ")
    with Guest(disks=disks, label="filesystem") as g:
        for cmd, expected in [
            ("lspci", "8086:2922"),
            ("lspci -v", "bars="),
            ("lsmod", "virtio-blk builtin"),
            ("lsblk", "sda1"),
            ("mount", "/dev/sda1 /home fat32 rw"),
            ("df", "fat32"),
            ("du /home", "bytes"),
            ("stat /home", "fat32"),
            ("cat /proc/meminfo", "PhysicalTotal"),
            ("cat /proc/interrupts", "vector=32"),
            ("cat /proc/partitions", "MBR"),
            ("cat /proc/mounts", "devfs"),
            ("ls /dev", "ttyS0"),
            ("ls /sys/bus/pci/devices", "00:1f.2"),
            ("cat /proc/devices", "ACTIVE"),
            ("cat /proc/dma", "00:1f.2"),
            ("cat /proc/filesystems", "fat32"),
            ("cat /proc/cpuinfo", "vendor"),
            ("cat /proc/version", g.version),
            ("fdisk -l", "start=2048"),
            ("blkid", "fat32"),
            ("dmesg", "GPT header CRC"),
            ("dmesg", "invalid FAT32 BPB"),
            ('cat "/home/user/Host long filename.txt"', "created on host"),
            ("mkdir /home/user/scripts", None),
            ('echo "hello $USER" >/home/user/test.txt', None),
            ("echo next >> /home/user/test.txt", None),
            ("cat < /home/user/test.txt | grep hello | wc", "1 2 11"),
            ('echo pipe | python -c "fd.write(1,fd.read(0,16))" > /tmp/redirect', None),
            ("cat /tmp/redirect", "\npipe\n"),
            ("head -n 1 /home/user/test.txt", "hello user"),
            ("tail -n 1 /home/user/test.txt", "next"),
            ("find /home", "/home/user/scripts"),
            ("cp /home/user/test.txt /tmp/a", None),
            ("mv /tmp/a /home/user/scripts/copied", None),
            ("mv /home/user/scripts/copied /home/user/scripts/renamed", None),
            ("cat /home/user/scripts/renamed", "next"),
            ("hexdump /home/user/test.txt", "68 65 6c 6c 6f"),
            ("echo /home/user/t*.txt", "/home/user/test.txt"),
            ('echo "print(41+1)" > /bin/answer.py', None),
            ("answer.py", "\n42\n"),
            ("cat /tmp/a", "no such file"),
            ("sync", "sync complete"),
        ]:
            reply = g.cmd(cmd, expected)
            assert "Traceback" not in reply, reply
        inline(g, "print(f.readbytes('/home/user/fragment.bin')==b'A'*512+b'B'*512)", "\nTrue\n")
        inline(g, "print(f.disks['sda1'].read_blocks(f.disks['sda1'].count))", "block bounds")
        inline(
            g,
            "a=fd.open('/home/user/bytes','w+'); fd.write(a,b'abcdef'); fd.lseek(a,1); b=fd.dup(a); print(fd.read(a,2),fd.read(b,2)); fd.close(b); fd.close(a)",
            "b'bc' b'de'",
        )
        inline(g, "fd.close(89)", "bad descriptor")
        inline(g, "a=fd.open('/dev/zero'); print(fd.read(a,16)==bytes(16)); fd.close(a)", "\nTrue\n")
        inline(
            g,
            "a=fd.open('/dev/sda1'); print(fd.ioctl(a,2),fd.ioctl(a,5)); fd.close(a)",
            "512 pci/00:1f.2/ahci/port0/part1",
        )
        g.cmd("cat /sys/class/block/sda1/id", "pci/00:1f.2/ahci/port0/part1")
        inline(g, "a=fd.open('/dev/null','w'); print(fd.write(a,b'abc')); fd.close(a)", "\n3\n")
        inline(g, "a=fd.open('/home/user/bytes')")
        g.cmd("umount /home", "mount busy")
        inline(g, "fd.close(3); print(len(fd.table))", "\n3\n")
        g.cmd("mkdir /mnt/test")
        inline(g, "print(f.disks['sda'].busy())", "\nTrue\n")
        dma = g.cmd("cat /proc/dma")
        for _ in range(4):
            g.cmd("umount /home")
            g.cmd("mount /dev/sda1 /home")
            g.cmd("cat /home/user/bytes", "abcdef")
        inline(
            g,
            "a=next(x for x in f.disks.values() if x.readonly and not x.parent and x.table=='volume'); f.attach(a.name,'/mnt/test')",
        )
        g.cmd("touch /mnt/test/file", "read-only")
        g.cmd("umount /mnt/test")
        assert dma == g.cmd("cat /proc/dma")
        inline(g, "f.write('/home/user/?','test')", "invalid FAT name")
        result = inline(
            g,
            "v=f.mounts['/home']; free=v.free; t=h.ticks_ms(); n=[f.write('/home/user/long sample number %d.txt'%i,'test'*500) for i in range(32)]; print(h.ticks_ms()-t,free-v.free,len(v.table),v.hits)",
        )
        print("32 FAT creates 2000 bytes each ms, allocated clusters, FAT bytes, lookups", result)
        assert int(result[0].split()[1]) >= 128
        inline(g, "n=[f.remove('/home/user/long sample number %d.txt'%i) for i in range(32)]")
        inline(
            g, "f.write('/home/user/large','Z'*262144); print(len(f.read('/home/user/large')))", "262144"
        )
        inline(g, "f.write('/home/user/large','short'); print(f.read('/home/user/large'))", "short")
        g.cmd("rm /home/user/test.txt")
        g.cmd("mkdir /home/user/empty")
        g.cmd("rmdir /home/user/empty")
        g.cmd("sync", "sync complete")
        print(g.cmd("cat /proc/blockcache", "hits="))
        print("PASS Unix and storage", g.checks, "checks", flush=True)
        g.power("shutdown")
    inspect(
        vol,
        files={
            "user/scripts/renamed": b"hello user\nnext\n",
            "user/large": b"short",
            "user/bytes": b"abcdef",
        },
    )


def full(root):
    from volume import Raw
    from kernel.fat import FAT
    import os
    from unittest.mock import patch

    path = create(root / "full.img", "volume")
    raw = Raw(path)
    free = FAT(raw.disk).capacity()[1]
    raw.file.close()
    filler = root / "filler"
    with filler.open("wb") as src:
        src.truncate(free)
    subprocess.run(["mcopy", "-i", path, filler, "::/FULL.BIN"], check=True)
    with patch.dict(os.environ, MEMORY="256M"):
        with Guest(disks=[("virtio", path, False)], label="full") as g:
            inline(g, "print(f.persistent.free)", "\n0\n")
            g.cmd("echo test > /home/user/new", "no space left")
            # At 256 MiB a full live image can exhaust pages before Python enters
            # user mode. Check both layers, then explicitly exercise heap exhaustion.
            result = g.cmd('python -c "bytearray(128*1024*1024)"')
            assert "MemoryError" in result or "[Errno 12] Out of memory" in result, result
            g.cmd("cat /home/PYOS.CFG", "mount=/home")
            g.cmd("sync", "sync complete")
            g.power("shutdown")
    with patch.dict(os.environ, MEMORY="256M", PYOS_BOOT_OPTIONS="ramboot=minimal"):
        with Guest("iso", label="low-heap") as g:
            g.cmd('python -c "bytearray(128*1024*1024)"', "MemoryError")
            g.cmd('python -c "print(41+1)"', "\n42\n")
            g.power("shutdown")
    inspect(path, offset=0)
    print("PASS full media and heap exhaustion recovery, 256 MiB VM")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for bus in ("virtio", "ahci"):
            raw(root, bus)
        files(root)
        full(root)
