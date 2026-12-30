"""Small administration commands over kernel objects and virtual files."""

from kernel.procfs import mount_report
from userspace.pycoreutils import arity


def drivers(c):
    return "".join(
        "%s builtin %s\n"
        % (
            name,
            " ".join(
                d.name for d in c.hw.devices.values() if d.driver == name and d.state == "ACTIVE"
            )
            or "inactive",
        )
        for name in c.fs.listdir("/sys/drivers")
    )


def describe(d):
    return "%s %d KiB %s %s %s %s %s %s" % (
        d.name,
        d.capacity() // 1024,
        "part" if d.parent else "disk",
        d.driver,
        "ro" if d.readonly else "rw",
        d.table or d.fstype or "-",
        d.mount or "-",
        d.error,
    )


def walk(fs, start):
    todo = [fs.path(start)]
    while todo:
        p = todo.pop()
        yield p
        if fs.node(p).directory:
            for name in reversed(fs.listdir(p)):
                todo.append(p.rstrip("/") + "/" + name)


def operate(cmd, args, c):
    f = c.fs
    out = c.stdout.write
    if cmd == "lspci":
        if args not in ([], ["-n"], ["-v"]):
            raise ValueError("lspci [-n|-v]")
        for d in c.hw.pci:
            out(d.describe(args == ["-v"]))
    elif cmd == "lsmod":
        out(drivers(c))
    elif cmd == "modprobe":
        raise OSError("built-in drivers bind at boot only")
    elif cmd in ("lsblk", "fdisk", "blkid"):
        if cmd == "fdisk" and args != ["-l"]:
            raise ValueError("fdisk -l")
        for d in f.disks.values():
            if cmd == "lsblk":
                out(describe(d) + "\n")
            elif cmd == "fdisk":
                out(
                    "%s start=%d count=%d type=%s %s\n"
                    % (
                        d.name,
                        d.start,
                        d.count,
                        getattr(d, "kind", d.table),
                        getattr(d, "label", ""),
                    )
                )
            elif d.fstype:
                out(
                    "/dev/"
                    + d.name
                    + " TYPE="
                    + d.fstype
                    + " PARTUUID="
                    + getattr(d, "uid", "-")
                    + "\n"
                )
    elif cmd == "mount":
        if not args:
            out(mount_report(f))
        else:
            ro = args[0] == "-r"
            if ro:
                args = args[1:]
            arity(args, 2, 2)
            f.attach(args[0], args[1], ro)
    elif cmd == "umount":
        arity(args, 1, 1)
        f.unmount(args[0])
    elif cmd == "sync":
        f.sync()
        out("sync complete\n")
    elif cmd == "df":
        out("Mount Type TotalKiB FreeKiB\n")
        for path, v in f.mounts.items():
            if v.kind in ("ramfs", "fat32", "systemfs", "ext2"):
                total, free = v.capacity()
                out("%s %s %d %d\n" % (path, v.kind, total // 1024, free // 1024))
    elif cmd in ("du", "find"):
        arity(args, 0, 1)
        total = 0
        for p in walk(f, args[0] if args else "."):
            if cmd == "du":
                total += f.stat(p)["size"]
            else:
                out(p + "\n")
        if cmd == "du":
            out("%d bytes\n" % total)
    elif cmd == "stat":
        arity(args, 1, 1)
        out(str(f.stat(args[0])) + "\n")
    elif cmd == "hexdump":
        arity(args, 1, 1)
        fd = c.fd.open(args[0])
        try:
            data = c.fd.read(fd, 512)
        finally:
            c.fd.close(fd)
        for i in range(0, len(data), 16):
            out("%04x  " % i + " ".join("%02x" % b for b in data[i : i + 16]) + "\n")
    else:
        n = 10
        if cmd == "grep":
            arity(args, 1, 2)
            pattern = args[0]
            args = args[1:]
        if cmd in ("head", "tail") and args and args[0] == "-n":
            arity(args, 2, 3)
            n = int(args[1])
            if n < 0:
                raise ValueError("negative line count")
            args = args[2:]
        arity(args, 0, 1)
        s = f.read(args[0]) if args else getattr(c, "stdin", None)
        if s is None:
            raise ValueError("file or input stream required")
        lines = s.split("\n")
        if not lines[-1]:
            lines.pop()
        if cmd == "wc":
            out("%d %d %d\n" % (s.count("\n"), len(s.split()), len(s.encode())))
        else:
            if cmd == "grep":
                lines = [line for line in lines if pattern in line]
                if not lines:
                    return 1
            else:
                lines = lines[:n] if cmd == "head" else lines[max(0, len(lines) - n) :]
            for line in lines:
                out(line + "\n")


def install(c):
    def command(name):
        def run(argv, context):
            return operate(name, argv, context)

        return run

    for (
        name
    ) in "lspci lsblk lsmod modprobe mount umount df du sync stat find grep head tail wc hexdump blkid fdisk".split():
        c.commands[name] = command(name)
