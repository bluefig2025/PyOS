"""Read-only inventory plus explicit, non-formatting mount operations."""

from gui.window import Window
from gui import ListView, ProgressBar
from graphics import heading, bold, mono


class DiskManager(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.minimum = 654, 445
        self.index = 0
        self.refresh()
        for i, item in enumerate(self.items):
            if item.mount == "/home":
                self.index = i

    def refresh(self):
        self.items = [self.fs.disks[k] for k in sorted(self.fs.disks)]
        self.index = max(0, min(self.index, len(self.items) - 1))
        self.invalidate()

    def select(self, i, double=False):
        self.index = i + self.offset
        self.invalidate()

    def key(self, k, e):
        if k in ("UP", "DOWN"):
            self.index += 1 if k == "DOWN" else -1
            self.refresh()

    def toggle(self, d):
        if d.mount:
            self.fs.unmount(d.mount)
        else:
            path = "/mnt/" + d.name
            if not self.fs.exists(path):
                self.fs.mkdir(path)
            self.fs.attach(d.name, path, True)
        self.refresh()
        for win in self.desktop.windows:
            if win.spec[0] == "pyfiles":
                if not self.fs.exists(win.path):
                    win.path = "/"
                win.refresh()

    def paint(self, s, t):
        s.text(20, 56, "Storage", t.ink, heading)
        self.button(s.w - 119, 54, 98, "Refresh", self.refresh)
        controllers = [d for d in self.context.hw.pci if d.code >> 16 == 1]
        s.text(
            20,
            92,
            "    /    ".join(d.name + " " + (d.driver or d.error or "unbound") for d in controllers)
            or "No storage controllers",
            t.muted,
            limit=s.w - 40,
        )
        if not self.items:
            s.text(20, 145, "No block devices detected", t.ink)
            return
        d = self.items[self.index]
        rows = (s.h - 200) // 34
        self.offset = max(0, self.index - rows + 1)
        names = [
            ("     " if x.parent else "") + "/dev/" + x.name
            for x in self.items[self.offset : self.offset + rows]
        ]
        s.round(18, 126, 176, s.h - 200, t.panel)
        view = ListView((18, 126, 176, 34 * len(names)), names, self.select, 34)
        view.index = self.index - self.offset
        self.actions.append(view)
        view.draw(s, t)
        x = 218
        s.text(x, 125, "/dev/" + d.name, t.ink, heading)
        s.text(s.w - 24, 131, "Partition" if d.parent else "Disk", t.accent, bold, "right")
        access = "Read only" if d.readonly or (d.mount and self.fs.mounts[d.mount].ro) else "Writable"
        mode = (d.parent.table if d.parent else d.table) or "Raw"
        fields = (
            ("Controller", d.driver + "   /   " + self.context.hw.devices[d.name].parent),
            ("Capacity", "%d KiB    /    %d B sectors" % (d.capacity() // 1024, d.sector)),
            ("Layout", mode + "   /   " + (d.fstype or "No filesystem")),
            ("Mount", (d.mount or "Unmounted") + "   /   " + access),
        )
        for i, (key, value) in enumerate(fields):
            s.text(x, 169 + 30 * i, key, t.muted)
            s.text(x + 116, 169 + 30 * i, value, t.ink, bold, limit=s.w - x - 128)
        if d.mount:
            total, free = self.fs.mounts[d.mount].capacity()
            ProgressBar((x, 296, s.w - x - 26, 9), total - free, total).draw(s, t)
            s.text(x, 316, "%d KiB free of %d KiB" % (free // 1024, total // 1024), t.accent)
        elif d.parent:
            s.text(x, 302, getattr(d, "label", "") or d.kind, t.muted, limit=s.w - x - 18)
        if d.error:
            s.text(x, 346, d.error, t.accent, limit=s.w - x - 20)
        self.button(
            20,
            s.h - 54,
            152,
            "Properties",
            lambda: self.message(getattr(d, "uid", "") or "%d sectors, %d errors" % (d.count, d.errors)),
        )
        self.button(
            s.w - 190,
            s.h - 54,
            168,
            "Unmount" if d.mount else "Mount read-only",
            lambda: self.toggle(d),
            selected=True,
            enabled=bool(d.mount or d.fstype),
        )
