"""Indexed, immutable files shared by the kernel VFS and ELF loader."""

from kernel.vfs import Node


def permissions(path):
    return 0o555 if path.startswith(("/bin/", "/usr/bin/", "/lib64/")) else 0o444


class SystemFS:
    kind = "systemfs"
    ro = True

    def __init__(self, files, dirs, reader):
        self.files, self.dirs, self.reader = files, dirs, reader
        # /usr/bin aliases already indexed /bin extents.
        self.size = sum(n for _, n in set(files.values()))

    def node(self, path):
        if path in self.files:
            node = Node()
            node.mode = permissions(path)
            node.size = self.files[path][1]
        elif path in self.dirs:
            node = Node(True)
            node.mode = 0o555
            node.size = 0
        else:
            raise OSError(2, "no such file or directory: " + path)
        return node

    def listdir(self, path):
        if not self.node(path).directory:
            raise OSError(20, "not a directory")
        return sorted(self.dirs[path])

    def read(self, path, offset, count):
        if offset < 0 or count < 0:
            raise OSError(22, "invalid read range")
        if path not in self.files:
            self.node(path)
            raise OSError(21, "is a directory")
        start, size = self.files[path]
        if offset >= size or not count:
            return b""
        return self.reader(start + offset, min(count, size - offset))

    def readbytes(self, path):
        return self.read(path, 0, self.node(path).size)

    def capacity(self):
        return self.size, 0

    def sync(self):
        pass
