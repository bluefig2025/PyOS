from gui.window import Window
from gui import TextField
from graphics import mono
from uapi import rpc


class Terminal(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.history = []
        self.index = self.offset = 0
        self.line = TextField()
        self.control("start")

    def receive(self, output, prompt, job):
        self.output, self.prompt, self.job = output, prompt, job
        self.invalidate()

    def control(self, op, source=""):
        self.receive(*rpc("terminal", op, source))

    def route(self, e):
        if e.kind == "MOUSE_WHEEL" and not self.dialog and not self.menu:
            self.offset = max(0, self.offset - 3 * e.dy)
            self.invalidate()
            return
        super().route(e)

    def key(self, k, e):
        cb = self.desktop.clipboard
        if self.job is not None:
            if k == "\x03":
                self.control("cancel")
            return
        if k == "ENTER":
            source = self.line.text
            if source:
                self.history.append(source)
                self.history = self.history[-64:]
            self.index = len(self.history)
            self.line = TextField()
            self.offset = 0
            self.control("run", source)
        elif k in ("PAGEUP", "PAGEDOWN"):
            self.offset = max(0, self.offset + (8 if k == "PAGEUP" else -8))
        elif k in ("UP", "DOWN"):
            self.index = max(0, min(len(self.history), self.index + (-1 if k == "UP" else 1)))
            self.line = TextField(self.history[self.index] if self.index < len(self.history) else "")
        elif k == "\x03" and e.shift:
            a, b = self.line.selection()
            cb.set(self.line.text[a:b] or self.output)
        elif k == "\x03":
            self.line = TextField()
            self.control("cancel")
        elif k == "\x04":
            self.control("eof")
        elif k == "\x0c":
            self.control("clear")
        else:
            self.offset = 0
            self.line.edit(k, cb, e.shift)

    def paint(self, s, t):
        fg, bg, prompt = (
            (0xDCE5FF, 0x0E1422, 0x75E8CC),
            (0xB7FFAD, 0x08211B, 0x7ADAC9),
            (0x112040, 0xEEF4FC, 0x006979),
        )[self.desktop.settings[5]]
        s.fill(bg)
        cols = (s.w - 28) // 8
        rows = (s.h - 60) // 19
        out = []
        for line in self.output.split("\n")[:-1]:
            for i in range(0, max(1, len(line)), cols):
                out.append(line[i : i + cols])
        self.offset = min(self.offset, max(0, len(out) - rows + 1))
        end = len(out) - self.offset
        y = 49
        for line in out[max(0, end - rows + 1) : end]:
            mark = line.find("$ ") + 2 if line.startswith("pyos:") and "$ " in line else 0
            if mark:
                s.text(14, y, line[:mark], prompt, mono)
            s.text(14 + mark * 8, y, line[mark:], fg, mono)
            y += 19
        p = self.prompt
        start = max(0, len(p) + self.line.pos - cols + 1)
        if not self.offset:
            s.text(14, y, p[start:], prompt, mono)
            x = 14 + 8 * max(0, len(p) - start)
            s.text(x, y, self.line.text[max(0, start - len(p)) :], fg, mono)
            s.rect(14 + 8 * (len(p) + self.line.pos - start), y + 1, 2, 17, prompt)
        else:
            s.text(14, y, "Page Down to resume", prompt, mono)
