from gui import TextArea, Menu, MenuBar, ListView, Scrollbar
from gui.window import Window
from graphics import bold, mono, inside
from kernel.vfs import normalize


class Editor(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.path = None
        self.saved_text = ""
        self.area = TextArea()
        self.modified = False
        self.minimum = 470, 290

    def track(self, path):
        if self.path:
            self.fs.release(self.path)
        self.path = self.fs.path(path) if path else None
        if self.path:
            self.fs.retain(self.path)

    def destroy(self):
        self.track(None)
        super().destroy()

    def open(self, path):
        data = self.fs.read(path) if path else ""
        self.track(path)
        self.saved_text = data
        self.area = TextArea(data)
        self.area.move(0)
        self.changed()

    def changed(self):
        self.modified = self.area.text != self.saved_text
        self.title = "PyEdit   /   " + (self.path or "Untitled") + ("  *" if self.modified else "")
        self.invalidate()

    def request(self, fn):
        if self.modified:
            self.ask("Discard unsaved changes?", fn)
        else:
            fn()

    def close(self):
        self.request(lambda: self.desktop.remove(self))

    def save(self, path):
        self.fs.write(path, self.area.text)
        self.track(path)
        self.saved_text = self.area.text
        self.changed()

    def destination(self, path):
        if self.fs.exists(path) and path != self.path:
            self.ask("Replace " + path + "?", lambda: self.save(path))
        else:
            self.save(path)

    def action(self, name):
        if name == "New":
            self.request(lambda: self.open(None))
        elif name == "Open":
            self.request(lambda: self.ask("Open text file", self.open, "/home/user/"))
        elif name == "Save" and self.path:
            self.save(self.path)
        elif name in ("Save", "Save As"):
            self.ask("Save document", self.destination, self.path or "/home/user/")
        elif name == "Help":
            self.message("Ctrl+S save, Ctrl+O open, Ctrl+A select all")
        else:
            self.area.edit(
                {
                    "Undo": "\x1a",
                    "Redo": "\x19",
                    "Cut": "\x18",
                    "Copy": "\x03",
                    "Paste": "\x16",
                    "Select all": "\x01",
                }[name],
                self.desktop.clipboard,
            )
            self.changed()

    def dropdown(self, i):
        labels = (
            ["New", "Open", "Save", "Save As"],
            ["Undo", "Redo", "Cut", "Copy", "Paste", "Select all"],
        )[i]
        self.menu = Menu(
            (10 + i * 66, 73, 150, 30 * len(labels)), labels, lambda j, double: self.action(labels[j])
        )
        self.invalidate()

    def paint(self, s, t):
        self.bar = MenuBar(
            (8, 42, s.w - 16, 30),
            [
                ("File", lambda: self.dropdown(0)),
                ("Edit", lambda: self.dropdown(1)),
                ("Help", lambda: self.action("Help")),
            ],
        )
        self.actions.append(self.bar)
        self.bar.draw(s, t)
        self.button(s.w - 88, 42, 79, "Save", lambda: self.action("Save"), selected=True)
        self.area.rect = (12, 80, s.w - 24, s.h - 123)
        self.area.draw(s, t)
        s.rect(1, s.h - 37, s.w - 2, 36, t.panel)
        row = self.area.text.count("\n", 0, self.area.pos) + 1
        col = self.area.pos - self.area.text.rfind("\n", 0, self.area.pos)
        s.text(
            16,
            s.h - 28,
            "Ln %d   Col %d    |    %d characters" % (row, col, len(self.area.text)),
            t.muted,
        )
        s.text(
            s.w - 22,
            s.h - 28,
            (
                "Unsaved"
                if self.modified
                else self.fs.resolve(self.path or "/")[0].kind.upper() + " document"
            ),
            t.accent,
            bold,
            "right",
        )

    def pointer(self, e):
        if e.kind in ("MOUSE_DOWN", "DRAG") and inside(self.area.rect, e.x, e.y):
            self.area.locate(e.x, e.y, e.kind == "DRAG")
            self.invalidate()

    def key(self, k, e):
        if k in ("\x13", "\x0f", "\x0e"):
            self.action({"\x13": "Save As" if e.shift else "Save", "\x0f": "Open", "\x0e": "New"}[k])
        else:
            self.area.edit(k, self.desktop.clipboard, e.shift)
            self.changed()


class Files(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.minimum = 610, 370
        self.back, self.forward = [], []
        self.path = "/"
        self.refresh()

    def refresh(self):
        self.names = self.fs.listdir(self.path)
        self.index = -1
        self.offset = 0
        self.invalidate()

    def go(self, path, record=True):
        self.fs.listdir(path)
        if record and path != self.path:
            self.back.append(self.path)
            self.forward = []
        self.path = path
        self.refresh()

    def perform(self, op):
        if op in ("Back", "Next"):
            src, dst = (self.back, self.forward) if op == "Back" else (self.forward, self.back)
            if src:
                previous = self.path
                self.go(src[-1], False)
                src.pop()
                dst.append(previous)
        elif op == "Up":
            self.go(normalize("..", self.path))
        elif op == "Refresh":
            self.refresh()
        elif op in ("Folder", "File", "Rename", "Move", "Copy"):

            def commit(value):
                dest = normalize(value, self.path)
                if self.fs.exists(dest):
                    raise OSError("Destination already exists")
                if op == "Folder":
                    self.fs.mkdir(dest)
                elif op == "File":
                    self.fs.write(dest, "")
                elif op == "Copy":
                    self.fs.copy(src, dest)
                else:
                    self.fs.move(src, dest)
                self.refresh()

            src = self.selected() if op not in ("Folder", "File") else ""
            self.ask(op + "   /   Name or path", commit, "")
        else:
            path = self.selected()
            n = self.fs.node(path)
            if op == "Open":
                if n.directory:
                    self.go(path)
                else:
                    self.desktop.launch("pyedit", path)
            elif op == "Delete":

                def remove():
                    self.fs.remove(path, n.directory)
                    self.refresh()

                self.ask("Delete " + path + "?", remove)
            elif op == "Info":
                meta = self.fs.stat(path)
                self.message(
                    ("Folder " if n.directory else "File ")
                    + path
                    + "   "
                    + str(meta["size"])
                    + " chars"
                    + ("   Read only" if meta["readonly"] else "")
                )

    def selected(self):
        if self.index < 0:
            raise ValueError("Select an item")
        return normalize(self.names[self.index], self.path)

    def select(self, i, double):
        self.index = i + self.offset
        self.invalidate()
        if double:
            self.perform("Open")

    def scroll(self, value):
        self.offset = value

    def key(self, k, e):
        if k == "ENTER":
            self.perform("Open")
        elif k == "BACKSPACE":
            self.perform("Up")
        elif k in ("UP", "DOWN") and self.names:
            self.index = max(0, min(len(self.names) - 1, self.index + (1 if k == "DOWN" else -1)))
            self.offset = max(0, min(self.index, max(self.offset, self.index - self.rows + 1)))
        elif k == "DELETE":
            self.perform("Delete")

    def paint(self, s, t):
        for i, op in enumerate(("Back", "Next", "Up", "Refresh", "Folder", "File")):
            enable = (
                bool(self.back)
                if i == 0
                else bool(self.forward) if i == 1 else self.path != "/" if i == 2 else True
            )
            self.button(
                12 + 83 * i,
                50,
                78,
                ("+ " if i >= 4 else "") + op,
                lambda op=op: self.perform(op),
                enabled=enable,
            )
        self.button(510, 50, 88, "Disks", lambda: self.desktop.launch("pydisk"))
        s.text(18, 93, self.path, t.accent, bold, limit=s.w - 36)
        s.rect(12, 122, s.w - 24, 1, t.border)
        self.rows = (s.h - 211) // 30
        rows = []
        for name in self.names[self.offset : self.offset + self.rows]:
            path = normalize(name, self.path)
            rows.append(
                ("DIR    " if self.fs.exists(path) and self.fs.node(path).directory else "FILE   ")
                + name
            )
        view = ListView((12, 126, s.w - 42, self.rows * 30), rows, self.select)
        view.index = self.index - self.offset
        self.actions.append(view)
        view.draw(s, t)
        if not rows:
            s.text(20, 140, "Empty directory", t.muted)
        if self.rows < len(self.names):
            bar = Scrollbar(
                (s.w - 24, 126, 10, self.rows * 30),
                self.offset,
                len(self.names) - self.rows,
                self.scroll,
            )
            self.actions.append(bar)
            bar.draw(s, t)
        for i, op in enumerate(("Open", "Rename", "Copy", "Move", "Delete", "Info")):
            self.button(
                12 + i * 92, s.h - 78, 86, op, lambda op=op: self.perform(op), enabled=self.index >= 0
            )
        vol = self.fs.resolve(self.path)[0]
        status = vol.kind.upper()
        if hasattr(vol, "disk"):
            status += "   /   " + vol.disk.name + "   /   %d KiB free" % (vol.capacity()[1] // 1024)
        elif vol.kind == "ramfs":
            status += "   /   Volatile"
        if vol.ro:
            status += "   /   Read only"
        s.text(
            16,
            s.h - 34,
            status + "   /   %d block devices" % len(self.fs.disks),
            t.muted,
            limit=s.w - 120,
        )
        s.text(s.w - 24, s.h - 34, str(len(self.names)) + " items", t.accent, bold, "right")
