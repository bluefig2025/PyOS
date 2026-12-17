"""RAM VFS. Providers supply live, read-only system files."""


def normalize(path, cwd="/"):
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError("invalid path")
    if len(path) > 256:
        raise ValueError("path too long")
    parts = []
    for part in (path if path.startswith("/") else cwd + "/" + path).split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part and part != ".":
            parts.append(part)
    return "/" + "/".join(parts)


class Node:
    def __init__(self, directory=False, data="", provider=None):
        self.directory = directory
        self.data = data
        self.provider = provider


class File:
    def __init__(self, fs, path, mode):
        if mode not in ("r", "w", "a"):
            raise ValueError("supported modes: r w a")
        self.fs, self.path, self.mode = fs, path, mode
        self.closed = False
        self.position = 0
        if mode == "r":
            fs.read(path)
        elif mode == "w":
            fs.write(path, "")
        else:
            if not fs.exists(path):
                fs.write(path, "")
            self.position = len(fs.read(path))

    def read(self, size=-1):
        self._check()
        data = self.fs.read(self.path)
        end = len(data) if size < 0 else self.position + size
        out = data[self.position : end]
        self.position += len(out)
        return out

    def write(self, data):
        self._check()
        if self.mode == "r":
            raise OSError("file is read-only")
        old = self.fs.read(self.path)
        if self.mode == "a":
            self.position = len(old)
        self.fs.write(self.path, old[: self.position] + data + old[self.position + len(data) :])
        self.position += len(data)
        return len(data)

    def _check(self):
        if self.closed:
            raise ValueError("file closed")

    def close(self):
        if not self.closed:
            self.fs.release(self.path)
        self.closed = True

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *args):
        self.close()


class RAMFS:
    kind = "ramfs"
    ro = False

    def __init__(self):
        self.nodes = {"/": Node(True)}
        self.cwd = "/"

    def path(self, p):
        return normalize(p, self.cwd)

    def node(self, p):
        path = self.path(p)
        if path not in self.nodes:
            raise OSError("no such file or directory: " + path)
        return self.nodes[path]

    def exists(self, p):
        return self.path(p) in self.nodes

    def parent(self, p):
        parent = p.rsplit("/", 1)[0] or "/"
        if not self.node(parent).directory:
            raise OSError("parent is not a directory")

    def mkdir(self, p):
        p = self.path(p)
        if p in self.nodes:
            raise OSError("already exists: " + p)
        self.parent(p)
        self.nodes[p] = Node(True)

    def chdir(self, p):
        if not self.node(p).directory:
            raise OSError("not a directory")
        self.cwd = self.path(p)

    def listdir(self, p="."):
        if not self.node(p).directory:
            raise OSError("not a directory")
        prefix = self.path(p).rstrip("/") + "/"
        return sorted(
            k[len(prefix) :]
            for k in self.nodes
            if k.startswith(prefix) and k != prefix and "/" not in k[len(prefix) :]
        )

    def read(self, p):
        n = self.node(p)
        if n.directory:
            raise OSError("is a directory")
        return n.provider() if n.provider else n.data

    def write(self, p, data):
        if not isinstance(data, str):
            raise TypeError("RAM files contain text")
        p = self.path(p)
        self.parent(p)
        if p in self.nodes:
            n = self.nodes[p]
            if n.directory or n.provider:
                raise OSError("not a writable file")
            n.data = data
        else:
            self.nodes[p] = Node(data=data)

    def virtual(self, p, provider):
        p = self.path(p)
        self.parent(p)
        if p in self.nodes:
            raise OSError("already exists")
        self.nodes[p] = Node(provider=provider)

    def remove(self, p, directory=False):
        p = self.path(p)
        n = self.node(p)
        if p == "/" or n.provider:
            raise OSError("protected path")
        if n.directory != directory:
            raise OSError("wrong file type")
        if directory and self.listdir(p):
            raise OSError("directory not empty")
        if directory and (self.cwd == p or self.cwd.startswith(p + "/")):
            raise OSError("directory in use")
        del self.nodes[p]

    def copy(self, source, dest):
        self.write(dest, self.read(source))

    def move(self, source, dest):
        source, dest = self.path(source), self.path(dest)
        if source == dest:
            self.node(source)
            return
        if self.node(source).provider:
            raise OSError("protected path")
        self.copy(source, dest)
        self.remove(source)

    def stat(self, p):
        n = self.node(p)
        return {
            "path": self.path(p),
            "directory": n.directory,
            "size": 0 if n.directory else len(self.read(p)),
            "readonly": bool(n.provider),
        }

    def readbytes(self, path):
        n = self.node(path)
        if n.directory:
            raise OSError("is a directory")
        if n.provider:
            return n.provider().encode()
        return n.data if isinstance(n.data, bytes) else n.data.encode()

    def writebytes(self, path, data):
        self.write(path, "")
        self.node(path).data = bytes(data)

    def sync(self):
        pass

    def capacity(self):
        try:
            import pyhal
        except ImportError:
            return 0, 0
        size = pyhal.memory()[3]
        return size, size - pyhal.heap_usage()


def under(path, base):
    return path == base or path.startswith(base.rstrip("/") + "/")


class VFS:
    def __init__(self):
        self.mounts = {"/": RAMFS()}
        self.cwd = "/"
        self.refs = {}
        self.disks = {}
        self.devices = {}
        self.stopping = False
        self.persistent = None

    def path(self, p):
        return normalize(p, self.cwd)

    def resolve(self, p):
        p = self.path(p)
        base = "/"
        for k in self.mounts:
            if len(k) > len(base) and under(p, k):
                base = k
        return self.mounts[base], p[len(base) :] or "/" if base != "/" else p

    def mount(self, path, volume):
        p = self.path(path)
        if (
            any(under(k, p) for k in self.mounts)
            or any(under(k, p) for k in self.refs)
            or under(self.cwd, p)
        ):
            raise OSError("mount point busy")
        if not self.node(p).directory:
            raise OSError("not a directory")
        if hasattr(volume, "disk"):
            if volume.disk.mount:
                raise OSError("disk already mounted")
            volume.disk.mount = p
        self.mounts[p] = volume

    def attach(self, name, path, ro=False):
        from kernel.fat import FAT

        if name.startswith("/dev/"):
            name = name[5:]
        if name not in self.disks:
            raise OSError("no such block device")
        d = self.disks[name]
        if d.table in ("GPT", "MBR", "invalid"):
            raise OSError("mount a partition")
        self.mount(path, FAT(d, ro))
        d.fstype = "fat32"

    def unmount(self, path):
        p = self.path(path)
        vol = self.mounts.get(p)
        if not vol or not hasattr(vol, "disk"):
            raise OSError("not a disk mount")
        if (
            under(self.cwd, p)
            or any(under(k, p) for k in self.refs)
            or any(k != p and under(k, p) for k in self.mounts)
        ):
            raise OSError("mount busy")
        vol.sync()
        vol.disk.invalidate()
        vol.disk.mount = ""
        if self.persistent is vol:
            self.persistent = None
        del self.mounts[p]

    def retain(self, p):
        self.refs[p] = self.refs.get(p, 0) + 1

    def release(self, p):
        self.refs[p] -= 1
        if not self.refs[p]:
            del self.refs[p]

    def node(self, p):
        vol, s = self.resolve(p)
        return vol.node(s)

    def exists(self, p):
        try:
            self.node(p)
        except OSError as err:
            if "no such file" in str(err):
                return False
            raise
        return True

    def chdir(self, p):
        if not self.node(p).directory:
            raise OSError("not a directory")
        self.cwd = self.path(p)

    def writable(self, p):
        vol, s = self.resolve(p)
        if self.stopping or vol.ro:
            raise OSError("read-only filesystem")
        return vol, s

    def listdir(self, p="."):
        vol, s = self.resolve(p)
        return vol.listdir(s)

    def mkdir(self, p):
        vol, s = self.writable(p)
        vol.mkdir(s)

    def virtual(self, p, provider):
        vol, s = self.writable(p)
        vol.virtual(s, provider)

    def readbytes(self, p):
        vol, s = self.resolve(p)
        return vol.readbytes(s)

    def read(self, p):
        return self.readbytes(p).decode()

    def writebytes(self, p, data):
        vol, s = self.writable(p)
        vol.writebytes(s, data)

    def write(self, p, data):
        if not isinstance(data, str):
            raise TypeError("text required")
        vol, s = self.writable(p)
        vol.write(s, data)

    def remove(self, p, directory=False):
        p = self.path(p)
        if (
            p in self.mounts
            or p in self.refs
            or (directory and (under(self.cwd, p) or any(under(k, p) for k in self.mounts)))
        ):
            raise OSError("path busy")
        vol, s = self.writable(p)
        vol.remove(s, directory)

    def copy(self, source, dest):
        self.writebytes(dest, self.readbytes(source))

    def move(self, source, dest):
        a, b = self.path(source), self.path(dest)
        if self.node(a).provider:
            raise OSError("protected path")
        if a == b:
            return
        src, sa = self.writable(a)
        dst, sb = self.writable(b)
        if src is dst and src.kind == "fat32" and src.same(sa, sb):
            return
        if a in self.refs or self.stat(a)["readonly"]:
            raise OSError("busy or read-only")
        self.copy(a, b)
        dst.sync()
        self.remove(a)

    def stat(self, p):
        vol, s = self.resolve(p)
        n = vol.node(s)
        size = getattr(n, "size", None)
        if size is None:
            size = 0 if n.directory else len(vol.readbytes(s))
        return dict(
            path=self.path(p),
            directory=n.directory,
            size=size,
            readonly=vol.ro or bool(n.provider) or getattr(n, "readonly", False),
            fs=vol.kind,
        )

    def open(self, p, mode="r"):
        p = self.path(p)
        f = File(self, p, mode)
        self.retain(p)
        return f

    def sync(self):
        for v in self.mounts.values():
            v.sync()
        for d in self.disks.values():
            if not d.parent and d.online:
                d.flush()

    def preference(self, key, value):
        path = "/etc/" + key
        if self.persistent and not self.persistent.ro:
            dest = "/home/" + key
            if not self.exists(dest) or self.read(dest) != value:
                self.write(dest, value)
        self.write(path, value)
