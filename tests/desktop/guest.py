"""Observe the real guest via serial and inject QEMU PS/2 events."""

import pathlib, sys, time, re, subprocess, os
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/boot"))
from test_boot import Guest


def wait(g, expr, timeout=38):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        state = g.cmd(
            'kpython -c "from kernel.main import context as c; d=c.desktop; a=d.active();print(bool('
            + expr
            + '))"'
        )
        if "\nTrue\n" in state:
            return
        time.sleep(0.15)
    raise AssertionError((expr, state, g.info(), g.cmd("ps")))


class DesktopGuest(Guest):
    def __init__(self, medium="iso", accel=None, resolution="1024x768", label="desktop",disks=(),legacy=False):
        self.legacy=legacy
        super().__init__(medium, accel, label, True, resolution,disks)
        self.width, self.height = map(int, resolution.split("x"))
        self.x, self.y = self.width // 2, self.height // 2

    def __enter__(self):
        with patch.dict(os.environ, PYOS_LEGACY="1" if self.legacy else "0"):
            super().__enter__()
        for message in [
            b"PyDesktop interactive",
            b"X.Org :0 root presented" if b"X.Org :0 root presented" in self.log else b"PyCompositor presented",
            b"USB mouse slot=" if self.medium == "usb" else b"PyInput IRQ1 / IRQ12 mouse=True",
        ]:
            assert message in self.log, self.log[-1500:]
        assert "mode=%dx%d" % (self.width, self.height) in self.info()
        return self

    def info(self):
        result = self.cmd("desktop-info")
        assert "mode=" in result, result
        return result

    def stats(self):
        return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", self.info())}

    def check(self, expr):
        result = self.cmd(
            'kpython -c "from kernel.main import context as c; d=c.desktop; a=d.active(); print(bool('
            + expr
            + '))"'
        )
        assert "\nTrue\n" in result, (expr, result)
        self.checks += 1

    def event(self, events, delay=0.026):
        self.qcmd("input-send-event", {"events": events})
        time.sleep(delay)

    def key(self, *keys):
        self.event(
            [
                dict(type="key", data={"down": down, "key": dict(type="qcode", data=k)})
                for down in [True, False]
                for k in (keys if down else reversed(keys))
            ],
            0.025,
        )

    def type(self, s):
        for ch in s:
            table = {
                " ": "spc",
                "/": "slash",
                ".": "dot",
                "\n": "ret",
                "-": "minus",
                "'": "apostrophe",
                "=": "equal",
                ",": "comma",
            }
            shifted = {
                "(": "9",
                ")": "0",
                "+": "equal",
                "_": "minus",
                "!": "1",
                "*": "8",
                ":": "semicolon",
            }
            if ch in shifted or ch.isupper():
                self.key("shift", shifted.get(ch, ch.lower()))
            else:
                self.key(table.get(ch, ch))
        time.sleep(0.06)

    def move(self, x, y, delay=0.12):
        while max(abs(x - self.x), abs(y - self.y)) > 240:
            self.move(
                self.x + max(-240, min(240, x - self.x)), self.y + max(-240, min(240, y - self.y)), 0.022
            )
        self.event(
            [
                dict(type="rel", data=dict(axis=axis, value=delta))
                for axis, delta in (("x", x - self.x), ("y", y - self.y))
            ],
            delay,
        )
        self.x, self.y = x, y

    def press(self, down, button="left"):
        self.event([dict(type="btn", data=dict(button=button, down=down))], 0.05)

    def click(self, x, y, count=1, button="left"):
        self.move(x, y)
        for _ in range(count):
            self.press(True, button)
            self.press(False, button)
        time.sleep(0.065)

    def drag(self, x, y, u, v):
        self.move(x, y)
        self.press(True)
        self.move(u, v)
        self.press(False)
        time.sleep(0.06)

    def window(self, name):
        info = self.info()
        m = re.search(r"\n" + name + r" (\d+) (\d+) (\d+) (\d+) RUNNING active", info)
        assert m, info
        return tuple(map(int, m.groups()))

    def close(self):
        self.key("alt", "f4")
        time.sleep(0.08)

    def shot(self, name):
        time.sleep(0.09)
        path = ROOT / "build" / ("desktop-" + name + ".ppm")
        self.qcmd("screendump", {"filename": str(path)})
        content = path.read_bytes().split(b"\n", 3)
        assert content[1] == ("%d %d" % (self.width, self.height)).encode()
        assert len(content[3]) == self.width * self.height * 3
        self.checks += 1
        return content[3]

    def restart(self):
        self.contains(self.cmd("logout"), "Text console restored")
        self.cmd("version", f"PyOS {self.version}")
        self.cmd("startdesktop", "PyDesktop interactive")
        self.x, self.y = self.width // 2, self.height // 2

    def healthy(self):
        state = self.stats()
        assert state["drops"] == state["errors"] == 0, state
        assert b"Traceback" not in self.log and b"CRITICAL" not in self.log, self.log[-1900:]
        return state
