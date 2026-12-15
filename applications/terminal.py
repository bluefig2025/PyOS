from gui.window import Window
from gui import TextField
from graphics import mono
from userspace.pyshell import run_line
from kernel import processes
import pyhal


class Terminal(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.stdout = self
        from kernel.devfs import Endpoint, Descriptors

        self.hw = self.context.hw
        self.fd = Descriptors(self.fs, Endpoint(self.context, "console", console=self))
        self.log, self.scheduler, self.commands = (
            self.context.log,
            self.context.scheduler,
            self.context.commands,
        )
        self.env = self.context.env.copy()
        self.cwd = self.fs.cwd
        self.fs.retain(self.cwd)
        self.history = []
        self.index = 0
        self.line = TextField()
        self.output = (
            "PyOS "
            + self.fs.read("/sys/version").strip()
            + "    |    PyShell\nType help for commands.\n\n"
        )
        self.offset = 0
        self.repl = self.job = None
        self.printed = 0
        self.block = ""

    def update(self, now):
        if self.job is None:
            if self.repl is None:
                return
            try:
                if processes.status(self.repl)[2] == "input":
                    return
            except ValueError:
                pass
            self.job = self.repl
        try:
            p = processes.status(self.job)
            if p[2] in ("ready", "sleeping"):
                if len(p[10]) > self.printed:
                    processes.display(p, self, self.printed)
                    self.printed = len(p[10])
                return
            self.job = None
            if p[2] == "input":
                processes.display(p, self, self.printed)
            else:
                self.repl = None
                self.block = ""
                self.env["?"] = str(processes.collect(p, self, self.printed))
        except (ValueError, OSError) as error:
            self.job = self.repl = None
            self.write(str(error) + "\n")
        if self.output and not self.output.endswith("\n"):
            self.write("\n")
        self.printed = 0
        self.invalidate()

    def prompt(self):
        if self.job is not None:
            return "[PID %d] Ctrl+C to stop " % self.job
        return ("... " if self.block else ">>> ") if self.repl is not None else "pyos:%s$ " % self.cwd

    def clear(self):
        self.output = ""
        self.offset = 0

    def write(self, s):
        self.output = (self.output + s)[-24576:]
        self.invalidate()

    def run(self, source):
        self.write(self.prompt() + source + "\n")
        self.line = TextField()
        self.offset = 0
        if source:
            self.history.append(source)
            self.history = self.history[-64:]
        self.index = len(self.history)
        old = self.fs.cwd
        try:
            self.fs.chdir(self.cwd)
            if self.repl is not None:
                if self.block or source.endswith(":"):
                    if source:
                        self.block += source + "\n"
                        return
                    source, self.block = self.block, ""
                if source:
                    pyhal.process_line(self.repl, source + "\n")
                    self.job = self.repl
                return
            if source.strip() == "python":
                self.repl = processes.launch([], self, True)
                self.job = self.repl
                self.write("MicroPython in user mode   |   Ctrl+D to return\n")
            else:
                self.env["?"] = str(run_line(source, self))
                self.fs.release(self.cwd)
                self.cwd = self.fs.cwd
                self.fs.retain(self.cwd)
        except Exception as err:
            self.write(str(err) + "\n")
            self.env["?"] = "2"
            if not self.fs.exists(self.cwd):
                self.cwd = "/"
        finally:
            self.fs.cwd = old if self.fs.exists(old) else "/"
            if self.output and not self.output.endswith("\n"):
                self.write("\n")

    def key(self, k, e):
        cb = self.desktop.clipboard
        if self.job is not None:
            if k == "\x03":
                processes.discard(self.job)
                self.job = self.repl = None
                self.block = ""
                self.printed = 0
                self.env["?"] = "130"
                self.write("^C\n")
            return
        if k == "ENTER":
            self.run(self.line.text)
        elif k in ("PAGEUP", "PAGEDOWN"):
            self.offset = max(0, self.offset + (8 if k == "PAGEUP" else -8))
        elif k in ("UP", "DOWN"):
            self.index = max(0, min(len(self.history), self.index + (-1 if k == "UP" else 1)))
            self.line = TextField(self.history[self.index] if self.index < len(self.history) else "")
        elif k == "\x03" and e.shift:
            a, b = self.line.selection()
            cb.set(self.line.text[a:b] or self.output)
        elif k == "\x03":
            self.block = ""
            self.line = TextField()
            self.write("^C\n")
        elif k == "\x04":
            if self.repl is not None:
                processes.discard(self.repl)
            self.repl = None
            self.block = ""
        elif k == "\x0c":
            self.clear()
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
        p = self.prompt()
        start = max(0, len(p) + self.line.pos - cols + 1)
        if not self.offset:
            s.text(14, y, p[start:], prompt, mono)
            x = 14 + 8 * max(0, len(p) - start)
            s.text(x, y, self.line.text[max(0, start - len(p)) :], fg, mono)
            s.rect(14 + 8 * (len(p) + self.line.pos - start), y + 1, 2, 17, prompt)
        else:
            s.text(14, y, "Page Down to resume", prompt, mono)

    def destroy(self):
        pid = self.job or self.repl
        if pid:
            processes.discard(pid)
        self.fs.release(self.cwd)
        for fd in list(self.fd.table):
            self.fd.close(fd)
        super().destroy()
