"""Per-window runtime. Widgets, event callbacks and paint logic live here."""

from uapi import rpc
from graphics import Surface
from gui import Theme, Clipboard
from pyinput import Event, EVENT_FIELDS


class Desktop:
    def __init__(self, w, h, fmt):
        self.w, self.h, self.format = w, h, fmt
        self.workspace = 0
        self.context = self
        self.fs = self
        self.clipboard = Clipboard()
        self.closing = False

    def visible(self, app):
        return False  # Damage is handled by the compositor.

    def remove(self, app):
        self.closing = True

    def launch(self, name, path=None):
        rpc("launch", name, path)

    def apply(self, save=True):
        if save:
            rpc("settings", self.settings)

    def read(self, path):
        return rpc("readtext", path)

    def write(self, path, text):
        rpc("writetext", path, text)

    def path(self, path):
        return rpc("path", path)

    def exists(self, path):
        return rpc("exists", path)

    def listdir(self, path):
        return rpc("entries", path)

    def stat(self, path):
        return rpc("meta", path)


def main():
    from applications.system import Calculator, About, Settings, Monitor
    from applications.documents import Editor, Files
    from applications.disk import DiskManager
    from applications.terminal import Terminal

    constructors = {
        "pycalculator": Calculator, "about": About, "pysettings": Settings,
        "pytop": Monitor, "pyedit": Editor, "pyfiles": Files,
        "pydisk": DiskManager, "pyterminal": Terminal,
    }
    result = None
    while True:
        cmd, args, settings = rpc("event", result)
        ops = None
        if cmd == "create":
            spec, geometry = args
            d = Desktop(*geometry)
            d.settings = settings
            a = constructors[spec[0]](d, spec)
        d.settings = settings
        try:
            if cmd == "paint":
                a.w, a.h = args
                a.surface = s = Surface(*args)
                d.theme = t = Theme(settings[2])
                a.actions = []
                a.paint(s, t)
                for child in a.children:
                    child.draw(s, t)
                if a.menu:
                    a.menu.draw(s, t)
                if a.dialog:
                    a.dialog.show(s, t)
                ops = s.ops
                a.dirty = False
            elif cmd == "event":
                fields, clipboard = args
                e = Event("", 0)
                for k, value in zip(EVENT_FIELDS, fields):
                    setattr(e, k, value)
                if clipboard is not None:
                    d.clipboard.text = clipboard
                a.route(e)
                if d.clipboard.changes:
                    rpc("copy", d.clipboard.text)
                    d.clipboard.changes = 0
            elif cmd == "close":
                a.close()
            elif cmd == "open":
                a.open(*args)
            elif cmd == "refresh":
                a.go(a.path if d.exists(a.path) else "/", False)
            elif cmd == "session":
                a.receive(*args)
            elif cmd == "inspect":
                result = a.area.text if args[0] == "area" else a.line.text
                continue
        except (ValueError, OSError) as err:
            a.message(str(err))
        state = {k: getattr(a, k) for k in (
            "title", "minimum", "modified", "path", "names", "stats",
            "expr", "error", "selected", "index", "mounts"
        ) if hasattr(a, k) and not callable(getattr(a, k))}
        state["dialog"] = a.dialog is not None
        state["hot"] = a.hot
        result = (state, a.dirty, d.closing, ops)
