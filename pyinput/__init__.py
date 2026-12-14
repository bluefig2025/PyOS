"""PyInput decodes the ordered IRQ ring at VM safe points."""

from drivers.keyboard import Keyboard


class Event:
    def __init__(self, kind, time, x=0, y=0):
        self.kind, self.time, self.x, self.y = kind, time, x, y
        self.key = self.text = ""
        self.code = self.buttons = self.button = self.dx = self.dy = 0
        self.shift = self.ctrl = self.alt = False
        self.target = None
        self.double = False


class Mouse:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.x, self.y = w // 2, h // 2
        self.packet = []
        self.buttons = self.errors = 0
        self.speed = 1
        self.last = 0

    def feed(self, b, now):
        if now - self.last > 200:
            self.packet = []
        self.last = now
        if not self.packet and not b & 8:
            self.errors += 1
            return []
        self.packet.append(b)
        if len(self.packet) < 3:
            return []
        flags, x, y = self.packet
        self.packet = []
        if flags & 192:
            self.errors += 1
            x = y = 0
        else:
            x -= 256 if flags & 16 else 0
            y -= 256 if flags & 32 else 0
        oldx, oldy = self.x, self.y
        self.x = min(self.w - 1, max(0, self.x + x * self.speed))
        self.y = min(self.h - 1, max(0, self.y - y * self.speed))
        events = []
        if (oldx, oldy) != (self.x, self.y):
            e = Event("MOUSE_MOVE", now, self.x, self.y)
            e.dx, e.dy, e.buttons = self.x - oldx, self.y - oldy, self.buttons
            events.append(e)
        for bit in (1, 2, 4):
            if (flags ^ self.buttons) & bit:
                self.buttons ^= bit
                e = Event("MOUSE_DOWN" if bit & flags else "MOUSE_UP", now, self.x, self.y)
                e.button, e.buttons = bit, self.buttons
                events.append(e)
        return events


SPECIAL = {
    1: "ESC",
    15: "TAB",
    28: "ENTER",
    14: "BACKSPACE",
    62: "F4",
    347: "SUPER",
    348: "SUPER",
    327: "HOME",
    335: "END",
    339: "DELETE",
    329: "PAGEUP",
    337: "PAGEDOWN",
    284: "ENTER",
}


class Input:
    def __init__(self, w, h):
        self.mouse = Mouse(w, h)
        self.keys = Keyboard()
        self.click = None
        self.drops = self.peak = self.count = 0

    def decode(self, b, now):
        if b >= 256:
            return self.mouse.feed(b - 256, now)
        code = (b & 127) + (256 if self.keys.extended else 0)
        ch = self.keys.feed(b)
        if b in (224, 250):
            return []
        e = Event("KEY_UP" if b & 128 else "KEY_DOWN", now)
        e.key, e.code = SPECIAL.get(code, ch or ""), code
        p = self.keys.pressed
        e.shift = 42 in p or 54 in p
        e.ctrl = 29 in p or 285 in p
        e.alt = 56 in p or 312 in p
        if ch and len(ch) == 1 and ch >= " " and not (e.ctrl or e.alt):
            t = Event("TEXT_INPUT", now)
            t.text, t.shift, t.code = ch, e.shift, code
            return [e, t]
        return [e]

    def drain(self, desktop):
        import pyhal

        depth, drops, _, _ = pyhal.input_info()
        self.peak = max(self.peak, depth)
        if self.drops != drops:
            self.drops = drops
            self.mouse.packet = []
            self.mouse.buttons = 0
            self.keys = Keyboard()
            desktop.capture = None
        for _ in range(min(96, depth)):
            b = pyhal.input_byte()
            if b < 0:
                break
            for e in self.decode(b, pyhal.ticks_ms()):
                self.count += 1
                if hasattr(desktop.context,"latest"):
                    desktop.context.latest["input/event1" if b>=256 else "input/event0"]=("%d %s %d %d %d %d\n"%(e.time,e.kind,e.code,e.x,e.y,e.buttons)).encode()
                desktop.dispatch(e)

    def clicked(self, e, target):
        old = self.click
        if (
            old
            and old[0] == target
            and e.time - old[1] <= 420
            and abs(e.x - old[2]) + abs(e.y - old[3]) <= 6
        ):
            e.double = True
            self.click = None
        else:
            self.click = (target, e.time, e.x, e.y)
