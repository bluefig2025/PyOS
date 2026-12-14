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
        out = data[self.position:end]
        self.position += len(out)
        return out

    def write(self, data):
        self._check()
        if self.mode == "r":
            raise OSError("file is read-only")
        old = self.fs.read(self.path)
        if self.mode == "a":
            self.position = len(old)
        self.fs.write(self.path, old[:self.position] + data + old[self.position + len(data):])
        self.position += len(data)
        return len(data)

    def _check(self):
        if self.closed:
            raise ValueError("file closed")

    def close(self):
        self.closed = True

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, *args):
        self.close()


class VFS:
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
        return sorted(k[len(prefix):] for k in self.nodes if k.startswith(prefix) and k != prefix and "/" not in k[len(prefix):])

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
        return {"path": self.path(p), "directory": n.directory,
                "size": 0 if n.directory else len(self.read(p)), "readonly": bool(n.provider)}

    def open(self, p, mode="r"):
        return File(self, self.path(p), mode)
