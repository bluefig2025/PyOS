"""PyGUI. Widgets use window-local bounds and bubble unhandled input."""

from graphics import inside, clip, regular, bold, mono


class Theme:
    def __init__(self, dark):
        self.bg, self.panel, self.ink, self.muted, self.border, self.select, self.accent = (
            (0x182336, 0x232F47, 0xF1F6FF, 0xADBFD9, 0x3B4B65, 0x264E69, 0x72E6D4)
            if dark
            else (0xF7F9FD, 0xE7EDF6, 0x16233C, 0x51627B, 0xCAD5E4, 0xC7E5FF, 0x006E81)
        )


class Clipboard:
    def __init__(self):
        self.text = ""
        self.changes = 0

    def set(self, text):
        self.text = text
        self.changes += 1

    def clear(self):
        self.set("")


class Widget:
    def __init__(self, rect=(0, 0, 0, 0)):
        self.rect = rect
        self.parent = None
        self.children = []
        self.enabled = True
        self.focus = self.hover = self.pressed = False

    def add(self, item):
        self.children.append(item)
        item.parent = self
        return item

    def destroy(self):
        for child in self.children[:]:
            child.destroy()
        if self.parent:
            self.parent.children.remove(self)
            self.parent = None

    def invalidate(self):
        if self.parent:
            self.parent.invalidate()

    def hit(self, x, y):
        if self.enabled and inside(self.rect, x, y):
            for item in reversed(self.children):
                hit = item.hit(x, y)
                if hit:
                    return hit
            return self

    def event(self, e):
        return False

    def bubble(self, e):
        item = self
        while item:
            if item.enabled and item.event(e):
                return True
            item = item.parent
        return False

    def paint(self, s, t):
        pass

    def draw(self, s, t):
        old = s.clip
        region = clip(old, self.rect)
        if region:
            s.clip = region
            self.paint(s, t)
            for child in self.children:
                child.draw(s, t)
            s.clip = old


class Layout:
    def __init__(self, vertical=True, padding=10, margin=6, align="stretch"):
        self.vertical, self.padding, self.margin, self.align = vertical, padding, margin, align

    def apply(self, rect, items):
        # Each entry is (widget, fixed extent or 0 for a flexible share).
        x, y, w, h = rect
        p = self.padding
        space = (h if self.vertical else w) - 2 * p - self.margin * (len(items) - 1)
        flex = (space - sum(i[1] for i in items)) // max(1, sum(1 for _, a in items if not a))
        pos = p
        for item, extent in items:
            length = extent or max(0, flex)
            cross = (w if self.vertical else h) - 2 * p
            width = (
                min(cross, item.rect[2 if self.vertical else 3]) if self.align != "stretch" else cross
            )
            offset = p + ((cross - width) // 2 if self.align == "center" else 0)
            item.rect = (
                (x + offset, y + pos, width, length)
                if self.vertical
                else (x + pos, y + offset, length, width)
            )
            pos += length + self.margin


class Panel(Widget):
    def paint(self, s, t):
        s.rect(*self.rect, t.panel)


class Label(Widget):
    def __init__(self, text, rect=(0, 0, 0, 0)):
        super().__init__(rect)
        self.text = text

    def set_text(self, text):
        self.text = text
        self.invalidate()

    def paint(self, s, t):
        x, y, w, h = self.rect
        s.text(x + 5, y + (h - 18) // 2, self.text, t.ink if self.enabled else t.muted)


class Button(Label):
    def __init__(self, text, action, rect=(0, 0, 0, 0)):
        super().__init__(text, rect)
        self.action = action
        self.selected = False

    def paint(self, s, t):
        x, y, w, h = self.rect
        s.round(
            x,
            y,
            w,
            h,
            (
                t.border
                if self.pressed
                else t.select if self.selected else t.border if self.hover else t.panel
            ),
            5,
        )
        if self.focus or self.selected:
            s.rect(x + 5, y + h - 2, w - 10, 2, t.accent)
        s.text(
            x + w // 2,
            y + (h - 18) // 2,
            self.text,
            t.ink if self.enabled else t.muted,
            regular,
            "center",
        )

    def event(self, e):
        if e.kind == "CLICK" or (e.kind == "KEY_DOWN" and e.key == "ENTER" and self.focus):
            self.action()
            self.invalidate()
            return True
        return False


class Checkbox(Button):
    def __init__(self, text, value, changed):
        self.caption, self.value, self.changed = text, value, changed
        super().__init__("", self.toggle)

    def toggle(self):
        self.value = not self.value
        self.changed(self.value)

    def paint(self, s, t):
        self.text = ("[x] " if self.value else "[ ] ") + self.caption
        super().paint(s, t)


class RadioButton(Checkbox):
    def __init__(self, text, group, changed):
        self.group = group
        super().__init__(text, not group, changed)
        group.append(self)

    def toggle(self):
        for other in self.group:
            other.value = other is self
        self.changed(self.caption)


class Separator(Widget):
    def paint(self, s, t):
        s.rect(*self.rect, t.border)


class ProgressBar(Widget):
    def __init__(self, rect, value, maximum):
        super().__init__(rect)
        self.value, self.maximum = value, maximum

    def paint(self, s, t):
        x, y, w, h = self.rect
        s.round(x, y, w, h, t.border, 3)
        s.round(x, y, max(0, min(w, w * self.value // max(1, self.maximum))), h, t.accent, 3)


class Scrollbar(Widget):
    def __init__(self, rect, position, maximum, changed):
        super().__init__(rect)
        self.position, self.maximum, self.changed = position, maximum, changed

    def paint(self, s, t):
        x, y, w, h = self.rect
        s.rect(x, y, w, h, t.panel)
        s.round(x, y + (h - 20) * self.position // max(1, self.maximum), w, 20, t.muted, 4)

    def event(self, e):
        if e.kind in ("CLICK", "DRAG"):
            self.position = max(
                0,
                min(self.maximum, (e.y - self.rect[1] - 10) * self.maximum // max(1, self.rect[3] - 20)),
            )
            self.changed(self.position)
            self.invalidate()
            return True


class ListView(Panel):
    def __init__(self, rect, items, select, row=30):
        super().__init__(rect)
        self.items, self.select, self.row = items, select, row
        self.index = -1

    def paint(self, s, t):
        x, y, w, h = self.rect
        for i, label in enumerate(self.items):
            if i * self.row >= h:
                break
            if self.index == i:
                s.rect(x, y + i * self.row, w, self.row, t.select)
            s.text(x + 10, y + i * self.row + (self.row - 18) // 2, label, t.ink)

    def event(self, e):
        if e.kind == "CLICK":
            i = (e.y - self.rect[1]) // self.row
            if 0 <= i < len(self.items):
                self.index = i
                self.select(i, e.double)
                self.invalidate()
            return True


class Menu(ListView):
    def paint(self, s, t):
        Panel.paint(self, s, t)
        super().paint(s, t)
        s.outline(*self.rect, t.border)


class MenuBar(Panel):
    def __init__(self, rect, actions):
        super().__init__(rect)
        Layout(False, 0, 2).apply(rect, [(self.add(Button(name, fn)), 64) for name, fn in actions])


class TextArea(Widget):
    def __init__(self, text="", multiline=True):
        super().__init__()
        self.text, self.multi = text, multiline
        self.pos = self.anchor = len(text)
        self.undo, self.redo = [], []
        self.top = self.left = 0

    def selection(self):
        return min(self.pos, self.anchor), max(self.pos, self.anchor)

    def replace(self, value):
        a, b = self.selection()
        self.undo.append((self.text, self.pos))
        if len(self.undo) > 32:
            self.undo.pop(0)
        self.redo = []
        self.text = self.text[:a] + value + self.text[b:]
        self.anchor = self.pos = a + len(value)
        self.invalidate()

    def move(self, pos, extend=False):
        self.pos = max(0, min(len(self.text), pos))
        if not extend:
            self.anchor = self.pos
        self.invalidate()

    def edit(self, k, cb, shift=False):
        a, b = self.selection()
        row = self.text.rfind("\n", 0, self.pos) + 1
        end = self.text.find("\n", self.pos)
        if end < 0:
            end = len(self.text)
        if k in ("\x1a", "\x19"):
            src, dst = (self.undo, self.redo) if k == "\x1a" else (self.redo, self.undo)
            if src:
                dst.append((self.text, self.pos))
                self.text, pos = src.pop()
                self.move(pos)
        elif k == "\x01":
            self.anchor, self.pos = 0, len(self.text)
        elif k in ("\x03", "\x18"):
            if a != b:
                cb.set(self.text[a:b])
                if k == "\x18":
                    self.replace("")
        elif k == "\x16":
            self.replace(cb.text if self.multi else cb.text.replace("\n", " "))
        elif k in ("LEFT", "RIGHT", "HOME", "END"):
            self.move({"LEFT": self.pos - 1, "RIGHT": self.pos + 1, "HOME": row, "END": end}[k], shift)
        elif k == "UP" and row:
            self.move(min(row - 1, self.text.rfind("\n", 0, row - 1) + 1 + self.pos - row), shift)
        elif k == "DOWN" and end < len(self.text):
            stop = self.text.find("\n", end + 1)
            self.move(min(stop if stop >= 0 else len(self.text), end + 1 + self.pos - row), shift)
        elif k in ("DELETE", "BACKSPACE"):
            if a == b:
                self.anchor = max(0, min(len(self.text), a + (-1 if k == "BACKSPACE" else 1)))
            self.replace("")
        elif k == "ENTER" and self.multi:
            self.replace("\n")
        elif len(k) == 1 and k >= " ":
            self.replace(k)
        self.invalidate()

    def locate(self, x, y, extend=False):
        lines = self.text.split("\n")
        row = max(0, min(len(lines) - 1, self.top + (y - self.rect[1] - 5) // 19))
        col = max(0, min(len(lines[row]), self.left + (x - self.rect[0] - 2) // 8))
        self.move(sum(len(v) + 1 for v in lines[:row]) + col, extend)

    def paint(self, s, t):
        x, y, w, h = self.rect
        s.rect(x, y, w, h, t.bg)
        cols, rows = max(1, (w - 12) // 8), max(1, (h - 8) // 19)
        lines = self.text.split("\n")
        row = self.text.count("\n", 0, self.pos)
        col = self.pos - self.text.rfind("\n", 0, self.pos) - 1
        self.top = max(0, min(row, max(self.top, row - rows + 1)))
        self.left = max(0, min(col, max(self.left, col - cols + 1)))
        a, b = self.selection()
        offset = sum(len(v) + 1 for v in lines[: self.top])
        for i, line in enumerate(lines[self.top : self.top + rows]):
            yy = y + 5 + i * 19
            l = max(0, a - offset - self.left)
            r = min(cols + 1, b - offset - self.left, len(line) - self.left + 1)
            if r > l:
                s.rect(x + 6 + l * 8, yy, (r - l) * 8, 19, t.select)
            s.text(x + 6, yy, line[self.left : self.left + cols + 1], t.ink, mono)
            offset += len(line) + 1
        s.rect(x + 6 + (col - self.left) * 8, y + 5 + (row - self.top) * 19, 2, 18, t.accent)


class TextField(TextArea):
    def __init__(self, text=""):
        super().__init__(text, False)


class Dialog(Panel):
    def __init__(self, title, accept, value=None):
        super().__init__()
        self.title, self.accept = title, accept
        self.field = TextField(value) if value is not None else None

    def show(self, s, t):
        x, y = (s.w - 386) // 2, (s.h - 138) // 2
        self.rect = x, y, 386, 138
        s.rect(x + 4, y + 5, 386, 138, t.border)
        s.rect(x, y, 386, 138, t.panel)
        s.outline(x, y, 386, 138, t.accent)
        s.text(x + 16, y + 13, self.title[:46], t.ink, bold, limit=356)
        if self.field:
            self.field.rect = x + 16, y + 45, 354, 32
            self.field.draw(s, t)
        elif len(self.title) > 46:
            s.text(x + 16, y + 46, self.title[46:], t.ink, limit=354)
        for offset, caption in ((196, "Cancel"), (286, "OK")):
            s.round(x + offset, y + 93, 82, 31, t.select if offset == 286 else t.bg)
            s.text(x + offset + 41, y + 99, caption, t.ink, bold, "center")


class MessageBox(Dialog):
    def __init__(self, message):
        super().__init__(message, lambda: None)
