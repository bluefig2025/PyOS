from gui import Widget, Dialog, MessageBox, Button, Scrollbar
from graphics import Surface, inside, bold, regular
from desktop.art import NIGHT, WHITE, MINT


class Window(Widget):
    def __init__(self, desktop, spec):
        super().__init__()
        self.desktop, self.spec = desktop, spec
        self.context = desktop.context
        self.fs = self.context.fs
        self.title = spec[1]
        self.state = "CREATED"
        self.hidden = self.maximized = False
        self.dirty = True
        self.dialog = self.menu = self.focused = self.hot = self.down = None
        self.saved = None
        self.surface = None
        self.minimum = (420, 280)
        self.actions = []
        self.rect = (0, 0, 1, 1)

    def extent(self):
        x, y, w, h = self.rect
        return x, y, w + 4, h + 5

    def invalidate(self):
        self.dirty = True
        if not self.hidden:
            self.desktop.damage.add(self.extent())

    def resize(self, x, y, w, h):
        d = self.desktop
        w, h = min(d.w, max(self.minimum[0], w)), min(d.work, max(self.minimum[1], h))
        x, y = max(0, min(d.w - w, x)), max(0, min(d.work - h, y))
        if not self.surface or (w, h) != (self.w, self.h):
            self.surface = Surface(w, h)
            self.w, self.h = w, h
            self.dirty = True
        d.damage.add(self.extent())
        self.rect = x, y, w, h
        d.damage.add(self.extent())

    def ask(self, title, action, value=None):
        self.dialog = Dialog(title, action, value)
        self.invalidate()

    def message(self, text):
        self.dialog = MessageBox(text)
        self.invalidate()

    def accept(self):
        dialog, self.dialog = self.dialog, None
        self.invalidate()
        if dialog.field:
            dialog.accept(dialog.field.text)
        else:
            dialog.accept()

    def destroy(self):
        self.state = "CLOSING"
        super().destroy()
        self.surface = self.dialog = self.menu = self.down = self.hot = self.focused = None
        self.actions = []
        self.state = "CLOSED"

    def close(self):
        self.desktop.remove(self)

    def button(self, x, y, w, label, action, h=30, selected=False, enabled=True):
        item = Button(label, action, (x, y, w, h))
        item.selected, item.enabled = selected, enabled
        item.hover = item.rect == self.hot
        item.pressed = item.rect == self.down
        self.actions.append(item)
        item.draw(self.surface, self.desktop.theme)

    def paint(self, s, t):
        pass

    def render(self):
        s, t = self.surface, self.desktop.theme
        s.fill(t.bg)
        self.actions = []
        s.clip = 1, 39, self.w - 2, self.h - 40
        self.paint(s, t)
        for child in self.children:
            child.draw(s, t)
        if self.menu:
            self.menu.draw(s, t)
        s.clip = s.bounds
        active = self is self.desktop.active()
        s.rect(0, 0, self.w, 38, NIGHT if active else 0x344259)
        s.round(14, 13, 12, 12, self.spec[4], 3)
        s.text(36, 9, self.title, WHITE, bold, limit=self.w - 162)
        x = self.w - 112
        s.rect(x + 6, 23, 12, 2, WHITE)
        s.outline(x + 43, 13, 12, 12, WHITE)
        if self.maximized:
            s.outline(x + 46, 10, 12, 12, WHITE)
        s.round(x + 69, 5, 36, 28, 0x963F57 if active else 0x526077, 5)
        s.line(x + 81, 14, x + 93, 25, WHITE)
        s.line(x + 93, 14, x + 81, 25, WHITE)
        s.outline(0, 0, self.w, self.h, 0x82D7DF if active else t.border)
        if not self.maximized:
            for i in (5, 10):
                s.line(self.w - 3 - i, self.h - 3, self.w - 3, self.h - 3 - i, t.muted)
        if self.dialog:
            self.dialog.show(s, t)
        self.dirty = False

    def target(self, x, y):
        for item in reversed(self.actions + self.children):
            hit = item.hit(x, y)
            if hit:
                return hit

    def route(self, e):
        if e.kind.startswith("FOCUS"):
            self.invalidate()
            return
        k = e.text if e.kind == "TEXT_INPUT" else e.key if e.kind == "KEY_DOWN" else ""
        if e.kind == "KEY_DOWN" and len(k) == 1 and k >= " ":
            return
        if e.kind == "KEY_UP":
            return
        if self.dialog:
            d = self.dialog
            if k == "ESC":
                self.dialog = None
            elif k == "ENTER":
                self.accept()
            elif k and d.field:
                d.field.edit(k, self.desktop.clipboard, e.shift)
            elif e.kind == "CLICK":
                x, y = e.x - d.rect[0], e.y - d.rect[1]
                if 93 <= y < 124 and 286 <= x < 368:
                    self.accept()
                elif 93 <= y < 124 and 196 <= x < 278:
                    self.dialog = None
                elif d.field and inside(d.field.rect, e.x, e.y):
                    d.field.locate(e.x, e.y)
            self.invalidate()
            return
        if self.menu:
            if e.kind == "CLICK":
                m, self.menu = self.menu, None
                if inside(m.rect, e.x, e.y):
                    m.event(e)
            elif k == "ESC":
                self.menu = None
            self.invalidate()
            return
        if k:
            if k == "TAB" and self.children:
                items = [c for c in self.children if c.enabled and isinstance(c, Button)]
                if items:
                    i = items.index(self.focused) + 1 if self.focused in items else 0
                    self.set_focus(items[i % len(items)])
                    return
            if self.focused and self.focused.bubble(e):
                return
            self.key(k, e)
            self.invalidate()
        elif e.kind in ("CLICK", "MOUSE_DOWN", "DRAG", "MOUSE_MOVE", "MOUSE_UP"):
            item = self.target(e.x, e.y)
            rect = item.rect if item else None
            if e.kind == "MOUSE_MOVE":
                if self.hot != rect:
                    self.hot = rect
                    for child in self.children:
                        child.hover = child is item
                    self.invalidate()
                return
            if e.kind == "MOUSE_DOWN":
                self.down = rect
                if item in self.children:
                    self.set_focus(item)
                if item:
                    item.pressed = True
                    self.invalidate()
            if e.kind == "MOUSE_UP":
                for child in self.children:
                    child.pressed = False
                if self.down:
                    self.invalidate()
                self.down = None
            if item and item.bubble(e):
                return
            self.pointer(e)

    def set_focus(self, item):
        if self.focused:
            self.focused.focus = False
        self.focused = item
        item.focus = True
        self.invalidate()

    def pointer(self, e):
        pass

    def key(self, k, e):
        pass

    def update(self, now):
        pass
