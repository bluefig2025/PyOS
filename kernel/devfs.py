"""Device endpoints. Raw block and framebuffer access is read-only."""

from kernel.descriptors import Descriptors


class Endpoint:
    def __init__(self, c, name, disk=None, console=None):
        self.c, self.name, self.disk = c, name, disk
        self.console = console or c.stdout
        self.writable = name in ("console", "tty0", "ttyS0", "null", "zero")

    def read(self, pos, n):
        import pyhal

        if self.disk:
            size = self.disk.sector
            n = min(n, self.disk.capacity() - pos)
            if n <= 0:
                return b""
            offset = pos % size
            return self.disk.read_blocks(pos // size, (n + offset + size - 1) // size)[
                offset : offset + n
            ]
        if self.name == "zero":
            return bytes(n)
        if self.name == "null":
            return b""
        if self.name == "fb0":
            return pyhal.fb_read(pos, n)
        if self.name.startswith("input/"):
            data = self.c.latest.get(self.name, b"")
            return data[pos : pos + n]
        if self.name == "ttyS0":
            b = pyhal.serial_read()
            return bytes((b,)) if b >= 0 else b""
        if (
            self.console is not self.c.stdout
            or not hasattr(self.console, "key")
            or getattr(self.console, "graphical", False)
        ):
            raise OSError("interactive input unavailable during graphical dispatch")
        return self.console.key().encode()[:n]

    def write(self, data):
        if not self.writable:
            raise OSError("protected device")
        if self.name == "ttyS0":
            print(data.decode(), end="")
        elif self.name not in ("null", "zero"):
            self.console.write(data.decode())
        return len(data)

    def ioctl(self, request):
        import pyhal

        if request == 5:
            return self.disk.identifier if self.disk else "char/" + self.name
        if request == 0:
            return self.name
        if request == 1 and self.disk:
            return self.disk.capacity()
        if request == 2 and self.disk:
            return self.disk.sector
        if request == 3 and self.name == "fb0":
            return pyhal.framebuffer()
        if request == 4 and self.name.startswith("input/"):
            return pyhal.input_info()
        raise OSError(25, "unsupported control")


def install(c):
    import pyhal

    c.latest = {}
    f = c.fs
    f.mkdir("/dev/input")
    names = ["null", "zero", "console", "tty0", "ttyS0", "input/event0"]
    if pyhal.input_info()[2]:
        names.append("input/event1")
    if pyhal.framebuffer()[0]:
        names.append("fb0")
    for name in names + list(f.disks):
        path = "/dev/" + name
        f.devices[path] = Endpoint(c, name, f.disks.get(name))
        f.virtual(
            path, lambda name=name: "device " + name + "\n" if name not in ("null", "zero") else ""
        )
    c.fd = Descriptors(f, f.devices["/dev/console"])
