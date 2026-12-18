"""PyDesktop window backed by one isolated Qt process."""

from gui.window import Window
from kernel import processes
import json


class QtWindow(Window):
    app = "qt"
    external_surface = True

    def __init__(self, desktop, spec, proc):
        super().__init__(desktop, spec)
        self.pid = proc.pid
        self.events = []
        self.title = "Qt"
        self.frames = 0
        proc.window = self

    def route(self, e):
        if e.kind.startswith("FOCUS") or self.dialog:
            return super().route(e)
        if e.kind in ("MOUSE_DOWN", "MOUSE_UP", "DRAG", "MOUSE_MOVE"):
            event = (e.kind, e.x, e.y - 38)
            if self.events and e.kind == "MOUSE_MOVE" and self.events[-1][0] == e.kind:
                self.events.pop()
        elif e.kind == "TEXT_INPUT":
            event = ("text", e.text)
        elif e.kind == "KEY_DOWN" and (len(e.key) > 1 or e.key < " "):
            event = ("key", e.key)
        else:
            return
        if len(self.events) < 128:
            self.events.append(event)

    def exchange(self, proc, op, addr, w, h):
        if op == 601:
            packet = json.dumps((self.w, self.h - 38, self.events)).encode()
            if len(packet) > w:
                return -22
            self.events.clear()
            return proc.put(addr, packet)
        if op == 603:
            self.title = proc.string(addr)[:64]
            self.invalidate()
            return 0
        if (w, h) != (self.w, self.h - 38):
            return -11
        self.surface.data[38 * w * 4 :] = proc.get(addr, w * h * 4)
        self.frames += 1
        self.invalidate()
        return 0

    def destroy(self):
        processes.discard(self.pid)
        super().destroy()
