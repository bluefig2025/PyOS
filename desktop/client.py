"""Window server. Only bounded drawing commands cross into the compositor."""

import gc
import pyhal
from graphics import regular, bold, mono, heading, icons
from gui.window import Window
from kernel import ipc, processes, workers
from kernel.vfs import normalize
from pyinput import EVENT_FIELDS


def draw(surface, ops):
    if type(ops) is not list or len(ops) > 512:
        raise ValueError("draw limit")
    for item in ops:
        tag = item[0]
        if tag == 1:
            _, x, y, text, color, font, align, limit = item
            if (type(text) is not str or len(text) > 512 or not 0 <= font < 4
                    or align not in ("left", "center", "right")):
                raise ValueError("invalid text")
            surface.text(x, y, text, color, (regular, bold, mono, heading)[font], align, limit)
            continue
        if tag == 3:
            _, x, y, size, index = item
            if size == 18 and index in (8, 9):
                pixels = icons.symbols["folder" if index == 8 else "file"]
            elif size in (20, 48) and 0 <= index < 8:
                pixels = (icons.small if size == 20 else icons.apps)[index]
            else:
                raise ValueError("invalid sprite")
            surface.sprite(x, y, size, pixels)
            continue
        if not all(type(v) is int and -8192 <= v <= 8192 for v in item[1:5]):
            raise ValueError("draw bounds")
        if tag == 2:
            _, x, y, w, h, color, radius, alpha, shadow, border = item
            if type(color) is not int or not (0 <= radius <= 128 and 0 <= alpha <= 255 and 0 <= shadow <= 32):
                raise ValueError("layer bounds")
            surface.layer(x, y, w, h, color, radius, alpha, shadow, border)
        elif tag in (0, 4):
            (surface.rect if tag == 0 else surface.outline)(*item[1:])
        else:
            raise ValueError("unknown drawing command")


class Snapshot:
    def __init__(self, **fields):
        for k, v in fields.items():
            setattr(self, k, v)


class Client(Window):
    def __init__(self, desktop, spec):
        super().__init__(desktop, spec)
        self.app = spec[0]
        self.tracked = self.session = self.channel = None
        self.next = 0
        try:
            if self.app == "pyterminal":
                from kernel.session import Session
                self.session = Session(desktop)
            self.channel = ipc.Channel(self.app, "import window_server; window_server.main()", self.service)
            self.pid = self.channel.pid
            self.send("create", spec[:2], (desktop.w, desktop.h, desktop.format))
        except Exception:
            self.destroy()
            raise

    def send(self, cmd, *args):
        state, dirty, closing, ops = self.channel.call(cmd, args, self.desktop.settings)
        for key in ("title", "minimum", "path", "modified", "names", "stats", "expr",
                    "error", "selected", "index", "hot"):
            if key in state:
                setattr(self, key, state[key])
        if "mounts" in state:
            self.items = [Snapshot(mount=v) for v in state["mounts"]]
        if self.dialog is None or self.dialog is True:
            self.dialog = True if state["dialog"] else None
        if closing:
            self.desktop.remove(self)
        elif dirty:
            self.invalidate()
        return ops

    # Debug inspection requests take a copy only when a diagnostic asks.
    @property
    def area(self):
        return Snapshot(text=self.channel.call("inspect", ("area",), self.desktop.settings))

    @property
    def line(self):
        return Snapshot(text=self.channel.call("inspect", ("line",), self.desktop.settings))

    @property
    def output(self):
        return self.session.output

    @property
    def job(self):
        return self.session.job

    @property
    def repl(self):
        return self.session.repl

    @property
    def env(self):
        return self.session.env

    def open(self, path):
        self.send("open", path)

    def close(self):
        self.send("close")

    def destroy(self):
        if self.channel:
            self.channel.close()
        if self.session:
            self.session.destroy()
        if self.tracked:
            self.fs.release(self.tracked)
        self.tracked = self.session = self.channel = None
        super().destroy()

    def paint(self, s, t):
        draw(s, self.send("paint", s.w, s.h))

    def render(self):
        # Client dialogs have already been painted in the application surface.
        if self.dialog is True:
            self.dialog = None
        super().render()

    def update(self, now):
        if self.session:
            self.session.update(now)
            if self.session.changed:
                self.send("session", *self.session.snapshot())
        if self.app == "pytop" and now >= self.next:
            self.next = now + 500
            self.invalidate()

    def route(self, e):
        if e.kind.startswith("FOCUS") or (self.dialog and self.dialog is not True):
            return super().route(e)
        if e.kind == "KEY_UP" or (e.kind == "KEY_DOWN" and len(e.key) == 1 and e.key >= " "):
            return
        paste = self.desktop.clipboard.text if e.key == "\x16" or e.kind == "CLICK" else None
        self.send("event", tuple(getattr(e, k) for k in EVENT_FIELDS), paste)

    def service(self, op, args):
        d, f, app = self.desktop, self.fs, self.app
        if op == "terminal" and self.session:
            return self.session.control(*args)
        if op == "system" and app in ("about", "pysettings"):
            return (pyhal.vendor(), f.read("/sys/architecture").strip(),
                    bool((f.persistent and not f.persistent.ro) or (getattr(f, "installed", False) and not f.mounts["/"].ro)), pyhal.BUILD_TYPE, pyhal.memory()[1])
        if op == "settings" and app == "pysettings":
            values = args[0]
            if len(values) != 7 or not all(type(v) is int and 0 <= v < m for v, m in zip(values, d.setting_limits)):
                raise ValueError("invalid settings")
            old, d.settings = d.settings, values
            try:
                d.apply()
            except Exception:
                d.settings = old
                d.apply(False)
                raise
            return
        if op == "copy" and app in ("pyterminal", "pyedit"):
            return d.clipboard.set(args[0])
        if app in ("pytop","pymonitor"):
            if op == "monitor":
                return self.monitor()
            if op == "ticks":
                return pyhal.user_ticks()
            if op == "manage":
                pid, done = args
                if pid in (self.pid,1) or workers.protected(pid):
                    raise OSError("protected service")
                return (processes.reap if done else processes.stop)(pid)
        if app == "pyedit":
            if op == "meta":
                return f.stat(args[0])
            if op == "track":
                path = f.path(args[0]) if args[0] else None
                if path:
                    f.retain(path)
                if self.tracked:
                    f.release(self.tracked)
                self.tracked = path
                return path
            if op == "kind":
                return f.resolve(args[0])[0].kind.upper()
            if op == "readtext":
                return f.read(args[0])
        if app in ("pyfiles", "pyedit"):
            if op == "exists":
                return f.exists(args[0])
            if op == "writetext":
                return f.write(*args)
        if app == "pyfiles":
            if op == "launch" and args[0] in ("pyedit", "pydisk", "pybrowser"):
                d.launch(*args)
                return
            if op == "normalize":
                return normalize(*args)
            if op == "entries":
                names = f.listdir(args[0])
                dirs = [n for n in names if f.node(normalize(n, args[0])).directory]
                return names, dirs
            if op == "volume":
                vol = f.resolve(args[0])[0]
                status = vol.kind.upper()
                if hasattr(vol, "disk"):
                    status += "   /   " + vol.disk.name + "   /   %d KiB free" % (vol.capacity()[1] // 1024)
                elif vol.kind == "ramfs":
                    status += "   /   Volatile"
                if vol.ro:
                    status += "   /   Read only"
                return status + "   /   %d block devices" % len(f.disks)
            if op == "meta":
                return f.stat(args[0])
            if op in ("mkdir", "copyfile", "move", "remove"):
                return getattr(f, {"copyfile":"copy"}.get(op, op))(*args)
        if app in ("pydisk","pydisks","pyinstaller"):
            if op == "inventory":
                return self.inventory()
            if op == "toggle":
                disk = f.disks[args[0]]
                if disk.mount:
                    f.unmount(disk.mount)
                else:
                    path = "/mnt/" + disk.name
                    if not f.exists(path):
                        f.mkdir(path)
                    f.attach(disk.name, path, True)
                for win in d.windows:
                    if win.app == "pyfiles" and hasattr(win, "send"):
                        win.send("refresh")
                return
        raise OSError(13, "unsupported window request")

    def inventory(self):
        f, hw = self.fs, self.context.hw
        controllers = "    /    ".join(x.name + " " + (x.driver or x.error or "unbound")
                                      for x in hw.pci if x.code >> 16 == 1)
        rows = []
        for key in sorted(f.disks):
            x = f.disks[key]
            row = {k: getattr(x, k, "") for k in ("name","driver","sector","fstype","mount","label",
                                                    "kind","error","uid","count","errors")}
            vol = f.mounts.get(x.mount)
            row.update(dict(controller=hw.devices[key].parent if key in hw.devices else x.identifier, capacity=x.capacity(),
                            parent=bool(x.parent), table=(x.parent or x).table,
                            readonly=bool(x.readonly or (vol and vol.ro)),
                            usage=vol.capacity() if vol else None))
            rows.append(row)
        return controllers or "No storage controllers", rows

    def monitor(self):
        d, f, r = self.desktop, self.fs, self.context.hw
        total, free, allocated, capacity = pyhal.memory()
        stats = (total, free, allocated, pyhal.heap_usage(), d.memory(), self.context.scheduler.tasks[0].runs)
        disks = [x for x in f.disks.values() if not x.parent]
        dma = sum(end - start for _, k, start, end, _ in r.resources.items if k == "dma")
        drivers = set(x.driver for x in r.devices.values() if x.driver)
        cache = sum(len(x.cache) * x.sector for x in disks) + sum(
            len(v.table) for v in f.mounts.values() if hasattr(v, "table"))
        irq = sum(pyhal.irqs(v) for v in r.interrupts.lines.values())
        activity = len(d.windows), d.frames, d.regions, d.input.drops
        hardware = len(r.pci), len(drivers), len(disks), len(f.mounts), irq
        storage = (dma // 1024, cache // 1024, sum(x.reads for x in disks),
                   sum(x.writes for x in disks), sum(x.errors for x in disks))
        rows = []
        for p in pyhal.processes():
            if p[0] != self.pid and not workers.protected(p[0]):
                state = ("event" if p[12] else "file I/O") if p[2] == "request" else p[2]
                row=(p[0], p[1], state, p[3], p[4], p[5])
                rows.append(row+(p[11],) if getattr(self,"external_surface",False) else row)
        rows.sort(key=lambda p: p[2] == "event")
        return stats, capacity, pyhal.user_ticks(), len(pyhal.cpu_info()), activity, hardware, storage, rows
