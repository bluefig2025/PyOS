"""User-side system call wrappers. No kernel imports."""

import os
import process
from wire import pack, unpack


def rpc(op, *args):
    code, value = unpack(process.exchange(pack((op, args))))
    if code:
        raise OSError(code, value)
    return value


class Descriptors:
    def open(self, path, mode="r"):
        return rpc("open", path, mode)

    def read(self, fd, n):
        if fd == 0:
            return process.read(fd, n)
        if n < 0:
            raise ValueError("read size")
        buf = bytearray()
        while len(buf) < n:
            size = min(32768, n - len(buf))
            data = rpc("read", fd, size)
            buf.extend(data)
            if len(data) < size:
                break
        return bytes(buf)

    def write(self, fd, data):
        if fd in (1, 2):
            return process.write(fd, data)
        if isinstance(data, str):
            data = data.encode()
        count = 0
        for i in range(0, len(data), 32768):
            count += rpc("write", fd, data[i : i + 32768])
        return count

    def close(self, fd):
        return rpc("close", fd)

    def dup(self, fd):
        return rpc("dup", fd)

    def lseek(self, fd, offset, whence=0):
        return rpc("lseek", fd, offset, whence)


fd = Descriptors()


class File:
    def __init__(self, path, mode="r", buffering=-1, encoding=None, errors=None, newline=None):
        self.binary = "b" in mode
        if buffering != -1 or newline not in (None, "", "\n"):
            raise ValueError("unsupported buffering or newline")
        if self.binary and any(arg is not None for arg in (encoding, errors, newline)):
            raise ValueError("binary files cannot use text options")
        self.encoding = "utf-8" if encoding in (None, "locale") else encoding
        self.errors = errors or "strict"
        self.name = os.fspath(path)
        self.mode = mode
        self.number = fd.open(self.name, mode.replace("b", "").replace("t", ""))
        self.closed = False

    def fileno(self):
        if self.closed:
            raise ValueError("closed file")
        return self.number

    def read(self, size=-1):
        data = fd.read(self.fileno(), 4194304 if size < 0 else size)
        return data if self.binary else data.decode(self.encoding, self.errors)

    def write(self, data):
        if self.binary != isinstance(data, (bytes, bytearray)):
            raise TypeError("file mode")
        n = fd.write(self.fileno(), data if self.binary else data.encode(self.encoding, self.errors))
        return n if self.binary else len(data)

    def seek(self, offset, whence=0):
        return fd.lseek(self.fileno(), offset, whence)

    def tell(self):
        return self.seek(0, 1)

    def flush(self):
        return rpc("sync", self.fileno())

    def close(self):
        if not self.closed:
            fd.close(self.number)
            self.closed = True

    def __del__(self):
        if not getattr(self, "closed", True):
            self.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def listdir(path="."):
    return rpc("listdir", path)


def stat(path):
    return rpc("stat", path)


def mkdir(path):
    return rpc("mkdir", path)


def remove(path):
    return rpc("remove", path, False)


def rmdir(path):
    return rpc("remove", path, True)


def rename(src, dest):
    return rpc("move", src, dest)


def getcwd():
    return rpc("cwd")


def chdir(path):
    return rpc("chdir", path)
