"""Character placement, wrapping and console policy in Python."""

import pyhal
from drivers.font import FONT


class Framebuffer:
    def __init__(self):
        self.resize()

    def resize(self):
        self.width, self.height, self.stride, self.format = pyhal.framebuffer()
        self.columns, self.rows = self.width // 8, self.height // 16
        self.x, self.y = 0, 0
        self.foreground, self.background = 0xD8E4ED, 0x101820
        if self.width:
            self.clear()

    def clear(self):
        if self.width:
            pyhal.fill(0, 0, self.width, self.height, self.background)
        self.x, self.y = 0, 0

    def position(self, x, y):
        if not 0 <= x < self.columns or not 0 <= y < self.rows:
            raise ValueError("cursor bounds")
        self.x, self.y = x, y

    def write(self, text):
        if not self.width:
            return
        for char in text:
            if char == "\n":
                self.x, self.y = 0, self.y + 1
            elif char == "\r":
                self.x = 0
            elif char == "\b":
                if self.x:
                    self.x -= 1
                    pyhal.fill(self.x * 8, self.y * 16, 8, 16, self.background)
            elif char >= " ":
                index = ord(char)
                if index >= 128:
                    index = 63
                pyhal.glyph(
                    self.x * 8,
                    self.y * 16,
                    FONT[index * 8 : index * 8 + 8],
                    self.foreground,
                    self.background,
                )
                self.x += 1
                if self.x >= self.columns:
                    self.x, self.y = 0, self.y + 1
            if self.y >= self.rows:
                pyhal.scroll(16, self.background)
                self.y = self.rows - 1
