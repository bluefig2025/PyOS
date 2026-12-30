"""PS/2 translated Set 1. Also accepts translated USB boot keyboard events."""
PLAIN = {1: "\x1b", 14: "\b", 15: "\t", 28: "\n", 57: " "}
for _start, _row in ((2, "1234567890-="), (16, "qwertyuiop[]"), (30, "asdfghjkl;'`"), (44, "zxcvbnm,./")):
    for _offset, _char in enumerate(_row):
        PLAIN[_start + _offset] = _char
PLAIN[43] = "\\"
SHIFTED = dict(zip("1234567890-=[];'`\\,./", "!@#$%^&*()_+{}:\"~|<>?"))


class Keyboard:
    def __init__(self):
        self.pressed = set()
        self.caps, self.extended = False, False

    def feed(self, scan):
        if scan == 0xfa:
            return None
        if scan == 0xe0:
            self.extended = True
            return None
        release, code = bool(scan & 0x80), scan & 0x7f
        key = code + (256 if self.extended else 0)
        extended, self.extended = self.extended, False
        if release:
            self.pressed.discard(key)
            return None
        repeat = key in self.pressed
        self.pressed.add(key)
        if extended:
            return {72: "UP", 80: "DOWN", 75: "LEFT", 77: "RIGHT", 28: "\n"}.get(code)
        if code == 58:
            if not repeat:
                self.caps = not self.caps
            return None
        char = PLAIN.get(code)
        if char is None:
            return None
        shift = 42 in self.pressed or 54 in self.pressed
        if "a" <= char <= "z":
            if 29 in self.pressed or 285 in self.pressed:
                return chr(ord(char) - 96)
            return char.upper() if shift != self.caps else char
        return SHIFTED.get(char, char) if shift else char
