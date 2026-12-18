"""Only the boot CPU touches the Python VFS, always outside interrupts."""

import pyhal
from kernel.descriptors import Descriptors
from kernel.vfs import normalize, under
from wire import pack, unpack

clients = {}


class Files:
    def __init__(self, fs):
        self.fs = fs
        self.cwd = fs.cwd
        self.fd = Descriptors(fs, None)
        fs.retain(self.cwd)

    def close(self):
        for number in list(self.fd.table):
            self.fd.close(number)
        self.fs.release(self.cwd)

    def path(self, value, write=False):
        p = normalize(value, self.cwd)
        if len(p) > 256 or under(p, "/dev"):
            raise OSError(13, "device access denied")
        if write and not (under(p, "/home/user") or under(p, "/tmp")):
            raise OSError(13, "outside writable directories")
        return p

    def call(self, op, args):
        f, fd = self.fs, self.fd
        if op == "cwd":
            return self.cwd
        if op in ("read", "write", "lseek", "dup", "close", "sync"):
            if type(args[0]) is not int or args[0] < 3:
                raise OSError(9, "bad descriptor")
            if op == "read" and (
                len(args) != 2 or type(args[1]) is not int or not 0 <= args[1] <= 32768
            ):
                raise ValueError("read size")
            if op == "sync":
                fd.get(args[0])
                return f.sync()
            return getattr(fd, op)(*args)
        if op == "open":
            path, mode = args
            if type(mode) is not str:
                raise ValueError("mode")
            return fd.open(self.path(path, mode != "r"), mode)
        if op == "chdir":
            path = self.path(args[0])
            if not f.node(path).directory:
                raise OSError(20, "not a directory")
            f.retain(path)
            f.release(self.cwd)
            self.cwd = path
            return
        if op == "move":
            return f.move(self.path(args[0], True), self.path(args[1], True))
        if op == "remove":
            return f.remove(self.path(args[0], True), bool(args[1]))
        if op in ("listdir", "stat", "mkdir"):
            return getattr(f, op)(self.path(args[0], op == "mkdir"))
        raise OSError(38, "unknown operation")


def response(handler, message):
    try:
        op, args = unpack(message)
        if type(op) is not str or type(args) is not tuple:
            raise ValueError("request format")
        return pack((0, handler(op, args)))
    except Exception as e:
        code = e.args[0] if isinstance(e, OSError) and e.args and type(e.args[0]) is int else 22
        return pack((code, str(e.strerror if isinstance(e, OSError) and e.strerror else e)[:160]))


def release(pid):
    from kernel import elf

    if pid in elf.running:
        elf.running[pid].close()
    service = clients.pop(pid, None)
    if service is not None:
        service.close()


def poll():
    from kernel import elf
    from drivers import virtnet

    virtnet.poll()
    if elf.running:
        elf.poll()
    if not clients:
        return
    for pid, state in pyhal.pending():
        if pid not in clients:
            continue
        if state:
            release(pid)
        else:
            pyhal.reply(pid, response(clients[pid].call, pyhal.request(pid)))


class Channel:
    """Synchronous, timer-bounded calls to a dedicated ring 3 service."""

    def __init__(self, name, entry, handler=None):
        self.handler = handler
        self.pid = pyhal.spawn(name, entry, name + "\x00", 8)
        try:
            self.receive(512)
        except Exception:
            self.close()
            raise

    def receive(self, budget=64):
        for _ in range(budget):
            pyhal.dispatch(self.pid)
            data = pyhal.request(self.pid)
            if data is None:
                p = pyhal.processes(self.pid)
                if p[2] == "ready":
                    continue
                raise RuntimeError("%s stopped (%s) %s" % (p[1], p[2], p[10].decode()[-480:]))
            op, args = unpack(data)
            if op == "event":
                return args[0]
            if not self.handler:
                raise RuntimeError("service has no capabilities")
            pyhal.reply(self.pid, response(self.handler, data))
        raise RuntimeError("service exceeded its time slice budget")

    def call(self, *args):
        pyhal.reply(self.pid, pack((0, args)))
        return self.receive()

    def close(self):
        from kernel.processes import discard

        if self.pid:
            discard(self.pid)
            self.pid = None
