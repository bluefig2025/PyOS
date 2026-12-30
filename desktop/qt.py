"""PyDesktop surfaces and capability-checked services for Qt processes."""

import json
import pyhal
from gui.window import Window
from kernel import processes
from desktop.client import Client


class QtWindow(Window):
    external_surface = True
    monitor = Client.monitor
    inventory = Client.inventory

    def __init__(self, desktop, spec, proc, wid=1):
        super().__init__(desktop, spec)
        self.app = spec[0]
        self.proc, self.pid, self.wid = proc, proc.pid, wid
        self.events = []
        self.frames = 0
        self.tracked = self.session = None
        self.modified = False
        self.path = None
        if not hasattr(proc, "windows"):
            proc.windows = {}
        proc.windows[wid] = self
        if self.app == "pyterminal":
            from kernel.session import Session

            self.session = Session(desktop)

    def send(self, op, *args):
        self.events.append([op, *args])

    def route(self, e):
        if self.dialog:
            return super().route(e)
        if self.proc.exe == "/bin/xsession":
            kind = {
                "KEY_DOWN": 2,
                "KEY_UP": 3,
                "MOUSE_DOWN": 4,
                "MOUSE_UP": 5,
                "MOUSE_MOVE": 6,
                "DRAG": 6,
            }.get(e.kind)
            if kind and len(self.events) < 128:
                code = (e.code + 8) & 255 if kind < 4 else {1: 1, 2: 3, 4: 2}.get(e.button, 0)
                if kind == 6 and self.events and self.events[-1][0] == 6:
                    self.events.pop()
                self.events.append((kind, code, e.x, e.y - 38))
            return
        if e.kind == "MOUSE_WHEEL":
            event = ("wheel", e.x, e.y - 38, e.dx, e.dy)
        elif e.kind in ("MOUSE_DOWN", "MOUSE_UP", "DRAG", "MOUSE_MOVE"):
            event = (e.kind, e.x, e.y - 38)
            if self.events and e.kind == "MOUSE_MOVE" and self.events[-1][0] == e.kind:
                self.events.pop()
        elif e.kind == "TEXT_INPUT":
            event = ("text", e.text)
        elif e.kind == "KEY_DOWN" and (len(e.key) > 1 or e.ctrl or e.key < " "):
            event = ("key", e.key, e.ctrl, e.shift)
        elif e.kind == "FOCUS_GAINED":
            event = ("activate",)
        else:
            return
        if len(self.events) < 128:
            self.events.append(event)

    def paint(self, s, t):
        if not self.frames:
            from graphics import regular

            s.rect(0, 38, self.w, self.h - 38, 0xF0F0F0)
            s.text(
                self.w // 2,
                self.h // 2,
                "Opening " + self.title + "...",
                0x303748,
                regular,
                "center",
            )

    def update(self, now):
        if self.session:
            self.session.update(now)

    def request(self, op, args):
        d = self.desktop
        if op == "snapshot" and self.session:
            return self.session.snapshot() if self.session.changed else None
        if op == "modified" and self.app == "pyedit":
            self.modified = bool(args[0])
            return
        if op == "config" and self.app in ("pysettings", "about"):
            from drivers import virtnet

            net = virtnet.adapter
            nic = (net.mac.hex(":"), net.rx, net.tx) if net and net.started else None
            return (
                d.settings,
                d.w,
                d.h,
                len(pyhal.cpu_info()),
                pyhal.VERSION,
                nic,
                pyhal.memory(),
                pyhal.ticks_ms(),
                (
                    self.fs.read("/etc/hostname").strip()
                    if self.fs.exists("/etc/hostname")
                    else "pyos"
                ),
            )
        if op == "disk" and self.app == "pysettings":
            d.launch("pydisk")
            return
        if op == "hostname" and self.app == "pysettings":
            name = args[0]
            if (
                not isinstance(name, str)
                or not 1 <= len(name) <= 63
                or not name.replace("-", "").isalnum()
                or not name.isascii()
            ):
                raise ValueError("Choose a name with letters, numbers or hyphens")
            self.context.commands["hostname"]([name], self.context)
            return
        return Client.service(self, op, args)

    def close(self):
        if self.modified:
            self.ask("Discard unsaved changes?", lambda: self.desktop.remove(self))
        else:
            self.desktop.remove(self)

    def destroy(self):
        self.proc.windows.pop(self.wid, None)
        if self.session:
            self.session.destroy()
        if self.tracked:
            self.fs.release(self.tracked)
        if not self.proc.windows:
            processes.discard(self.pid)
        super().destroy()


def exchange(proc, op, addr, w, h, wid):
    windows = proc.windows
    win = windows.get(wid)
    if op == 600:
        if win:
            return 0
        if not windows or not 1 <= wid <= 65535:
            return -22
        desktop = next(iter(windows.values())).desktop
        win = desktop.launch("qt", proc=proc, wid=wid)
        if not win:
            return -12
        if 100 <= w <= 1920 and 60 <= h <= 1080:
            win.resize(*win.rect[:2], w, h + 38)
        return 0
    if not win:
        return -2
    if op == 601:
        packet = json.dumps((win.w, win.h - 38, win.events)).encode()
        if len(packet) > w:
            return -22
        win.events.clear()
        return proc.put(addr, packet)
    if op == 603:
        win.title = proc.string(addr)[:64]
        win.invalidate()
        return 0
    if op == 604:
        if len(windows) > 1:
            win.desktop.remove(win)
        return 0
    if op == 605:
        if w > 262144 or h > 524288:
            return -22
        try:
            name, args = json.loads(proc.get(addr, w))
            result = win.request(name, args)
            data = json.dumps([True, result]).encode()
        except Exception as err:
            data = json.dumps([False, str(err)]).encode()
        if len(data) > h:
            return -7
        return proc.put(addr, data)
    if (w, h) != (win.w, win.h - 38):
        return -11
    win.surface.data[38 * w * 4 :] = proc.get(addr, w * h * 4)
    win.frames += 1
    win.invalidate()
    return 0
