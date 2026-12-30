"""Coordinate the X root, framebuffer, desktop surfaces and preview timeout."""

import pyhal
from drivers import qemu_display as adapter
from desktop.xcursor import XPointer
from desktop.art import landscape
from graphics import Surface, Damage

PREF = "display.cfg"


class Display:
    def __init__(self, desktop, context):
        self.desktop = desktop
        self.context = context
        self.modes = adapter.MODES if not pyhal.boot_info()[0] & 2 and adapter.supported(context) else ()
        # Pin both buffers before launching clients. Frequent mode changes can
        # otherwise fragment the supervisor heap and prevent a rollback.
        if self.modes:
            capacity = max(w * h for w, h in self.modes) * 4
            try:
                buffers = bytearray(capacity), bytearray(capacity)
                desktop.scanout_buffer, desktop.wall_buffer = buffers
            except MemoryError:
                self.modes = ()
        if not hasattr(context, "boot_mode"):
            context.boot_mode = pyhal.framebuffer()[:2]
        self.boot = context.boot_mode
        self.pending = self.owner = self.previous = None
        self.deadline = 0
        self.result = ""
        self.reset_input = False
        if self.modes:
            try:
                saved = tuple(map(int, context.fs.read("/etc/" + PREF).split()))
                # A different launcher resolution overrides an old preference.
                if saved[:2] == self.boot and saved[2:] in self.modes:
                    adapter.switch(context, saved[2:])
            except (OSError, ValueError):
                pass

    def request(self, pid, action, *args):
        d = self.desktop
        current = (d.w, d.h)
        if action == "list":
            return self.modes, self.boot, current
        if not self.modes or d.locked:
            raise PermissionError("Display switching is unavailable")
        if action == "preview":
            if self.owner is not None:
                raise ValueError("Another display change is in progress")
            if not all(type(i) is int for i in args) or args not in self.modes or args == current:
                raise ValueError("Select another supported resolution")
            self.owner, self.pending, self.previous = pid, args, current
            self.deadline = pyhal.ticks_ms() + 10000
            self.result = ""
            return
        if action == "status" and self.owner is None:
            return current, 0, self.result
        if pid != self.owner:
            raise PermissionError("This display preview has ended")
        if action == "status":
            return (
                current,
                (-1 if self.pending else max(1, (self.deadline - pyhal.ticks_ms() + 999) // 1000)),
                "",
            )
        if action == "revert":
            self.revert()
            return
        if action == "keep" and not self.pending and pyhal.ticks_ms() < self.deadline:
            fs = self.context.fs
            fs.preference(PREF, " ".join(map(str, self.boot + current)))
            fs.sync()
            self.finish(
                "Resolution saved"
                if getattr(fs, "installed", False) or (fs.persistent and not fs.persistent.ro)
                else "Resolution set for this session"
            )
            return self.result
        raise ValueError("Wait for the display to finish switching")

    def finish(self, message):
        self.pending = self.owner = self.previous = None
        self.result = message

    def revert(self):
        if self.previous == (self.desktop.w, self.desktop.h):
            self.finish("Display change cancelled")
        elif self.pending != self.previous:
            self.pending = self.previous
            self.deadline = pyhal.ticks_ms() + 10000

    def shutdown(self):
        if self.previous and pyhal.framebuffer()[:2] != self.previous:
            try:
                adapter.switch(self.context, self.previous)
            except (OSError, ValueError) as error:
                self.context.log.log("WARNING", str(error))

    def tick(self):
        d = self.desktop
        if self.reset_input:
            self.reset_input = False
            d.input.connect()
        if self.owner is not None and (
            self.owner not in d.clients or pyhal.ticks_ms() >= self.deadline
        ):
            self.revert()

    def acknowledge(self, width, height, success):
        target = (width, height)
        if self.pending != target:
            return -22
        try:
            if not success:
                raise OSError("X.Org could not switch resolutions")
            self.resize(*target)
        except Exception as error:
            self.finish("Display change failed. " + (str(error) or type(error).__name__))
            self.context.log.log("WARNING", self.result)
            return -22
        if self.previous == target:
            self.finish("Previous resolution restored")
        else:
            self.pending = None
            self.deadline = pyhal.ticks_ms() + 15000
        return 0

    def resize(self, w, h):
        d = self.desktop
        # Allocate before changing hardware so allocation failure is reversible.
        back = Surface(w, h, d.scanout_buffer)
        damage = Damage(back.bounds)
        panel = Surface(w, d.top)
        wall = landscape(
            w, h, d.settings[0], (0x16315A, 0x205050, 0x402E57)[d.settings[1]], d.wall_buffer
        )
        pointer = XPointer()
        adapter.switch(self.context, (w, h))
        d.w, d.h, d.stride = w, h, w
        d.work = h - (76 if h < 680 else 90)
        d.menu()
        d.back, d.wall, d.panel, d.damage, d.pointer = back, wall, panel, damage, pointer
        d.layers.update((0, 1, 2, 3))
        d.panel_dirty = d.dock_dirty = True
        d.input.click = None
        m = d.input.mouse
        m.w, m.h, m.x, m.y, m.buttons = w, h, w // 2, h // 2, 0
        self.reset_input = True
        d.events.clear()
