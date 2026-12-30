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


class PadGesture:
    """One contact sequence, from the first finger down to the last lift."""

    def __init__(self, now):
        self.start = now
        self.previous = {}
        self.travel = self.peak = self.held = 0
        self.cancelled = self.scrolled = False
        self.axis = None
        self.rx = self.ry = 0

    def feed(self, mouse, points, palm, button, now):
        current = {i: (x, y) for i, x, y in points}
        count = len(current)
        self.peak = max(self.peak, count)
        self.cancelled |= palm or count > 2 or count != len(points)
        if button:
            self.held = self.held or (2 if count == 2 and button == 1 else button)
            self.cancelled = True
        else:
            self.held = 0
        events = mouse.position(mouse.x, mouse.y, self.held, now)
        if not count:
            if (not self.cancelled and not self.scrolled and self.peak
                    and now - self.start < 240 and self.travel < 1800):
                events += mouse.position(mouse.x, mouse.y, self.peak, now)
                events += mouse.position(mouse.x, mouse.y, 0, now)
            return events
        old, self.previous = self.previous, current
        if current.keys() != old.keys():
            # Re-anchor on finger changes to prevent jumps and scroll drift.
            self.rx = self.ry = 0
            self.axis = None
            return events
        dx = sum(x - old[i][0] for i, (x, y) in current.items()) // count
        dy = sum(y - old[i][1] for i, (x, y) in current.items()) // count
        self.travel += max(abs(x - old[i][0]) + abs(y - old[i][1])
                           for i, (x, y) in current.items())
        if palm or self.peak > 2:
            return events
        if count == self.peak == 1:
            # Retain fractional pixels so slow movement survives rounding.
            self.rx += dx * mouse.w * mouse.speed
            self.ry += dy * mouse.h * mouse.speed
            x, y = round(self.rx / 32768), round(self.ry / 32768)
            self.rx -= x * 32768
            self.ry -= y * 32768
            return events + mouse.position(mouse.x + x, mouse.y + y, self.held, now)
        if count == 2 and not self.held:
            self.rx += dx
            self.ry += dy
            if self.axis is None and max(abs(self.rx), abs(self.ry)) >= 1900:
                self.axis = "y" if abs(self.ry) >= abs(self.rx) else "x"
            if self.axis:
                amount = self.ry if self.axis == "y" else self.rx
                ticks = min(4, abs(amount) // 1900) * (1 if amount > 0 else -1)
                if ticks:
                    self.scrolled = True
                    e = Event("MOUSE_WHEEL", now, mouse.x, mouse.y)
                    if self.axis == "y":
                        e.dy = ticks
                        self.ry -= ticks * 1900
                    else:
                        e.dx = ticks
                        self.rx -= ticks * 1900
                    events.append(e)
        return events


class Mouse:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.x, self.y = w // 2, h // 2
        self.packet = []
        self.buttons = self.errors = 0
        self.speed = 1
        self.last = 0
        self.contact = None

    def touch(self, sample, now):
        mode, x, y, button = sample
        if mode == "cancel":
            self.contact = None
            return self.position(self.x, self.y, 0, now)
        if mode == "relative":
            return self.position(self.x + x * self.speed, self.y + y * self.speed, button, now)
        if mode == "screen":
            if x < 0:
                return self.position(self.x, self.y, 0, now)
            return self.position(x * (self.w-1) // 65535, y * (self.h-1) // 65535, button, now)
        if mode == "pad":
            points, palm = (() if x < 0 else ((0, x, y),)), False
        else:
            points, palm = x, y
        gesture = self.contact or PadGesture(now)
        self.contact = gesture if points or button else None
        return gesture.feed(self, points, palm, button, now)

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
        return self.position(self.x + x * self.speed, self.y - y * self.speed, flags, now)

    def position(self, x, y, flags, now):
        oldx, oldy = self.x, self.y
        self.x = min(self.w - 1, max(0, x))
        self.y = min(self.h - 1, max(0, y))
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
    350: "POWER",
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
        if isinstance(b, (tuple, list)):
            return self.mouse.touch(b, now)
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

    def connect(self):
        from kernel import workers

        self.driver = workers.input_driver
        self.driver.call("reset", (self.mouse.w, self.mouse.h))

    def drain(self, desktop):
        import pyhal

        depth, drops, _, _ = pyhal.input_info()
        self.peak = max(self.peak, depth)
        if self.drops != drops:
            self.drops = drops
            self.connect()
            self.mouse.buttons = 0
            desktop.capture = None
        raw_bytes = [pyhal.input_byte() for _ in range(min(96, depth))]
        hardware = getattr(desktop.context, "hw", None)
        power = getattr(hardware, "power_button", None)
        if power and power.poll(pyhal.ticks_ms()) and not getattr(desktop, "locked", False):
            desktop.menu("System")
        for source in getattr(hardware, "touch", ()):
            sample = source.poll()
            if sample is not None:
                raw_bytes.append(sample)
        for start in range(0, len(raw_bytes), 24):
            raw = raw_bytes[start:start+24]
            events, self.mouse.errors = self.driver.call("batch", (raw, pyhal.ticks_ms(), self.mouse.speed))
            for fields in events:
                e = Event("", 0)
                for key, value in zip(EVENT_FIELDS, fields):
                    setattr(e, key, value)
                mouse = e.kind.startswith("MOUSE")
                if mouse:
                    self.mouse.x, self.mouse.y, self.mouse.buttons = e.x, e.y, e.buttons
                self.count += 1
                if hasattr(desktop.context, "latest"):
                    desktop.context.latest["input/event1" if mouse else "input/event0"] = (
                        "%d %s %d %d %d %d\n" % (e.time, e.kind, e.code, e.x, e.y, e.buttons)
                    ).encode()
                if e.key == "POWER":
                    if e.kind == "KEY_DOWN" and not getattr(desktop, "locked", False):
                        desktop.menu("System")
                else:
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


EVENT_FIELDS = (
    "kind", "time", "x", "y", "key", "text", "code", "buttons", "button",
    "dx", "dy", "shift", "ctrl", "alt", "double",
)
