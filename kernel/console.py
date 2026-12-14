import pyhal
from drivers.keyboard import Keyboard
from drivers.framebuffer import Framebuffer


class Console:
    def __init__(self, scheduler):
        self.framebuffer = Framebuffer()
        self.graphical = False
        self.keyboard = Keyboard()
        self.scheduler = scheduler
        self.escape = ""
        self.skip_lf = False

    def write(self, text):
        print(text, end="")
        if not self.graphical:
            self.framebuffer.write(text)

    def clear(self):
        print("\x1b[2J\x1b[H", end="")
        if not self.graphical:
            self.framebuffer.clear()

    def key(self):
        while True:
            self.scheduler.step()
            scan = pyhal.keyboard_read()
            if scan >= 0:
                char = self.keyboard.feed(scan)
                if char:
                    self.scheduler.notify("input")
                    return char
            code = pyhal.serial_read()
            if code >= 0:
                char = chr(code)
                if self.escape:
                    self.escape += char
                    if self.escape in ("\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"):
                        result = {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT"}[char]
                        self.escape = ""
                        return result
                    if len(self.escape) >= 3:
                        self.escape = ""
                    continue
                if char == "\x1b":
                    self.escape = char
                    continue
                if char == "\n" and self.skip_lf:
                    self.skip_lf = False
                    continue
                self.skip_lf = char == "\r"
                self.scheduler.notify("input")
                return "\n" if char == "\r" else "\b" if char == "\x7f" else char
            pyhal.idle()

    def readline(self, prompt, history=None):
        history = history if history is not None else []
        self.write(prompt)
        line, cursor, index = "", 0, len(history)
        while True:
            char = self.key()
            if char == "\n":
                self.write("\n")
                return line
            if char == "\x03":
                self.write("^C\n")
                return ""
            if char == "\x04" and not line:
                self.write("\n")
                return char
            old = line
            if char == "LEFT":
                cursor = max(0, cursor - 1)
            elif char == "RIGHT":
                cursor = min(len(line), cursor + 1)
            elif char in ("UP", "DOWN"):
                index = max(0, index - 1) if char == "UP" else min(len(history), index + 1)
                line = history[index] if index < len(history) else ""
                cursor = len(line)
            elif char == "\b":
                if cursor:
                    line = line[:cursor - 1] + line[cursor:]
                    cursor -= 1
            elif len(char) == 1 and char >= " " and len(line) < 512:
                line = line[:cursor] + char + line[cursor:]
                cursor += 1
            # Redraw with backspace so serial and framebuffer share behavior.
            # Cursor remains at the end visually; edits use the logical cursor.
            if line != old:
                if len(line) == len(old) + 1 and line.startswith(old):
                    self.write(line[-1])
                    continue
                self.write("\b" * len(old) + line + " " * max(0, len(old) - len(line)))
                if len(old) > len(line):
                    self.write("\b" * (len(old) - len(line)))
