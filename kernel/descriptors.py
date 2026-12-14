"""Byte-oriented descriptor tables with shared offsets and per-context stdio."""


class Description:
    def __init__(self, path, mode, device=None):
        self.path, self.mode, self.device = path, mode, device
        self.offset = 0
        self.refs = 1


class Descriptors:
    def __init__(self, fs, console):
        self.fs = fs
        self.table = {i: Description(None, "r" if i == 0 else "w", console) for i in range(3)}

    def get(self, fd):
        if fd not in self.table:
            raise OSError(9, "bad descriptor")
        return self.table[fd]

    def slot(self):
        for fd in range(64):
            if fd not in self.table:
                return fd
        raise OSError(24, "descriptor limit")

    def open(self, path, mode="r"):
        if mode not in ("r", "w", "a", "r+", "w+", "a+"):
            raise ValueError("mode")
        fd = self.slot()
        f = self.fs
        path = f.path(path)
        dev = f.devices.get(path)
        if dev:
            if mode != "r" and not dev.writable:
                raise OSError("read-only device")
        else:
            if mode.startswith("r"):
                if f.node(path).directory:
                    raise OSError("is a directory")
                if mode == "r+" and f.stat(path)["readonly"]:
                    raise OSError("read-only")
            elif mode.startswith("w") or not f.exists(path):
                f.writebytes(path, b"")
            elif f.stat(path)["readonly"] or f.node(path).directory:
                raise OSError("cannot append")
        self.table[fd] = Description(path, mode, dev)
        f.retain(path)
        return fd

    def dup(self, fd):
        ref = self.get(fd)
        new = self.slot()
        self.table[new] = ref
        ref.refs += 1
        return new

    def close(self, fd):
        ref = self.get(fd)
        del self.table[fd]
        ref.refs -= 1
        if not ref.refs and ref.path:
            self.fs.release(ref.path)

    def lseek(self, fd, offset, whence=0):
        ref = self.get(fd)
        if ref.device and not getattr(ref.device, "disk", None):
            raise OSError(29, "not seekable")
        if whence == 1:
            offset += ref.offset
        elif whence == 2:
            offset += ref.device.disk.capacity() if ref.device else self.fs.stat(ref.path)["size"]
        elif whence != 0:
            raise ValueError("whence")
        if offset < 0:
            raise ValueError("negative offset")
        ref.offset = offset
        return offset

    def read(self, fd, size):
        r = self.get(fd)
        if "r" not in r.mode and "+" not in r.mode:
            raise OSError(9, "not readable")
        if size < 0 or size > 4194304:
            raise ValueError("read size")
        if not size:
            return b""
        if r.device:
            data = r.device.read(r.offset, size)
        else:
            data = self.fs.readbytes(r.path)[r.offset : r.offset + size]
        r.offset += len(data)
        return data

    def write(self, fd, data):
        r = self.get(fd)
        if r.mode == "r":
            raise OSError(9, "not writable")
        if not isinstance(data, (bytes, bytearray)):
            raise TypeError("bytes required")
        data = bytes(data)
        if r.device:
            return r.device.write(data)
        old = self.fs.readbytes(r.path)
        pos = len(old) if "a" in r.mode else r.offset
        if pos + len(data) > 4194304:
            raise OSError("file size limit")
        self.fs.writebytes(
            r.path, old[:pos] + bytes(max(0, pos - len(old))) + data + old[pos + len(data) :]
        )
        r.offset = pos + len(data)
        return len(data)

    def ioctl(self, fd, request):
        dev = self.get(fd).device
        if not dev:
            raise OSError(25, "not a device")
        return dev.ioctl(request)
