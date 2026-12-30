import pyhal, gc, sys
from desktop.compositor import Compositor
from gui import Theme, Clipboard
from pyinput import Input, Event
from graphics import inside
from userspace.pyshell import run_line

PREF = "/etc/desktop.conf"


class Desktop(Compositor):
    def __init__(self, context):
        super().__init__()
        from applications.registry import registry

        from kernel.elf import available

        self.qt = available()
        if self.qt:
            registry += (
                (
                    "qt",
                    "Fingerprint",
                    "SHA-256 with Qt and PySide6",
                    "Development",
                    0x69EFCB,
                    (660, 425),
                    None,
                ),
            )
        from kernel.elf import files
        if getattr(self, "x11", False) and "/bin/pybrowser" in files:
            registry += (
                ("pybrowser", "PyBrowser", "Browse the web and local HTML", "Internet",
                 0x54C5FF, (min(920, self.w - 24), min(560, self.work - self.top - 8)), None),
            )
        self.registry = registry
        self.context = context
        self.input = Input(self.w, self.h)
        self.input.connect()
        self.clipboard = Clipboard()
        self.windows, self.tabs = [], []
        self.hovered = self.error = self.capture = self.popup = self.menu_name = None
        self.running = True
        self.serial = ""
        self.setting_limits = (4, 3, 2, 3, 3 if getattr(self, "x11", False) else 2, 3, 2)
        self.settings = [3, 0, 0, 0, 0, 0, 1]
        try:
            values = [int(v) for v in context.fs.read(PREF).split()]
            if len(values) == 7 and values[4] == 2 and self.setting_limits[4] == 2:
                values[4] = 0
            if (
                len(values) == 7
                and sum(1 for v, m in zip(values, self.setting_limits) if 0 <= v < m) == 7
            ):
                self.settings = values
        except (OSError, ValueError):
            pass
        self.apply(False)
        context.log.log(
            "INFO",
            "PyGraphics %dx%d stride %d format %d" % (self.w, self.h, self.stride, self.format),
        )
        if pyhal.app(7) == 2:
            context.log.log("INFO", "PyInput USB boot session")
        else:
            context.log.log("INFO", "PyInput IRQ1 / IRQ12 mouse=" + str(pyhal.input_info()[2]))

    def apply(self, save=True):
        self.theme = Theme(self.settings[2])
        self.input.mouse.speed = 1 + self.settings[3]
        value = " ".join(str(i) for i in self.settings)
        if save:
            self.context.fs.preference("desktop.conf", value)
        else:
            self.context.fs.write(PREF, value)
        self.rebuild()

    def visible(self, a):
        return not a.hidden and a.workspace == self.workspace

    def switch(self, index, carry=False):
        if index == self.workspace:
            return
        prev = self.active()
        self.menu()
        self.input.click = None
        self.capture = None
        if self.hovered:
            self.hovered.hot = None
            self.hovered.invalidate()
            self.hovered = None
        self.shape = "arrow"
        if carry and prev:
            prev.workspace = index
            self.windows.remove(prev)
            self.windows.append(prev)
            prev.invalidate()
        self.workspace = index
        self.focus(prev)
        self.damage.add(self.back.bounds)

    def snap(self, a, side):
        if side == "UP":
            if not a.maximized:
                self.maximize(a)
            return
        if a.maximized:
            self.maximize(a)
            if side == "DOWN":
                return
        if side == "DOWN":
            if a.unsnapped:
                a.resize(*a.unsnapped)
                a.unsnapped = None
            else:
                self.minimize(a)
            return
        if not a.unsnapped:
            a.unsnapped = a.rect
        w = max(a.minimum[0], self.w // 2)
        a.resize(0 if side == "LEFT" else self.w - w, self.top, w, self.work - self.top)

    def active(self):
        for a in reversed(self.windows):
            if self.visible(a):
                return a

    def focus(self, previous):
        current = self.active()
        for a, kind in ((previous, "FOCUS_LOST"), (current, "FOCUS_GAINED")):
            if a and a in self.windows and current is not previous:
                e = Event(kind, pyhal.ticks_ms())
                e.target = a
                self.guard(a, a.route, e)
        self.panel_dirty = self.dock_dirty = True

    def raise_window(self, a):
        if a.workspace != self.workspace:
            self.switch(a.workspace)
        prev = self.active()
        self.windows.remove(a)
        self.windows.append(a)
        a.hidden = False
        a.state = "RUNNING"
        a.invalidate()
        self.focus(prev)

    def remove(self, a):
        prev = self.active()
        self.damage.add(a.extent())
        self.capture = None
        self.input.click = None
        if self.hovered is a:
            self.hovered = None
        self.windows.remove(a)
        self.tabs.remove(a)
        a.destroy()
        self.focus(prev)

    def minimize(self, a):
        a.hidden = True
        a.state = "WAITING"
        self.damage.add(a.extent())
        self.focus(a)

    def maximize(self, a):
        if a.maximized:
            a.resize(*a.saved)
        else:
            a.saved = a.rect
            a.resize(0, self.top, self.w, self.work - self.top)
        a.maximized = not a.maximized
        a.invalidate()

    def launch(self, name, path=None, proc=None, wid=1, xdisplay=None):
        a = None
        try:
            if len(self.tabs) >= 8:
                raise ValueError("Eight windows are already open")
            spec = next(r for r in self.registry if r[0] == name)
            if self.qt and not proc:
                from kernel import elf

                argv = ["-m", "qtbridge"]
                if name != "qt":
                    argv += ["--builtin", name, path or ""]
                proc = elf.create(argv, self.context, name=name)
            if xdisplay:
                from desktop.x11 import XWindow

                a = XWindow(self, spec, xdisplay, wid)
            elif proc:
                from desktop.qt import QtWindow

                a = QtWindow(self, spec, proc, wid)
            else:
                a = spec[-1](self, spec)
            w, h = spec[5]
            offset = (len(self.local()) % 5) * 28
            a.resize((self.w - w) // 2 + offset, (self.top + self.work - h) // 2 + offset, w, h)
            if path and not proc:
                a.open(path)
            prev = self.active()
            self.windows.append(a)
            self.tabs.append(a)
            a.state = "RUNNING"
            self.focus(prev)
            return a
        except Exception as err:
            __import__("traceback").print_exception(err)
            if not a and proc and wid == 1:
                from kernel import processes

                processes.discard(proc.pid)
            if a and a not in self.windows:
                a.destroy()
            self.failure(name + " launch failed: " + str(err))

    def failure(self, text):
        self.error = text
        self.damage.add(self.back.bounds)
        self.context.log.log("ERROR", text)

    def guard(self, a, fn, *args):
        try:
            fn(*args)
        except Exception as err:
            __import__("traceback").print_exception(err)
            if isinstance(err, (OSError, ValueError)) and fn != a.render:
                a.message(str(err))
                return
            a.state = "FAILED"
            if a in self.windows:
                self.remove(a)
            self.failure(a.title + ": " + str(err))

    def info(self):
        m = self.input.mouse
        data = (
            "mode=%dx%d cursor=%d,%d buttons=%d frames=%d presents=%d total_ms=%d max_ms=%d present_ms=%d regions=%d bytes=%d graphics=%d depth=%d peak=%d drops=%d errors=%d events=%d windows=%d ticks=%d heap=%d theme=%d"
            % (
                self.w,
                self.h,
                m.x,
                m.y,
                m.buttons,
                self.frames,
                self.presents,
                self.total_ms,
                self.max_ms,
                self.present_ms,
                self.regions,
                self.copied,
                self.memory(),
                pyhal.input_info()[0],
                self.input.peak,
                self.input.drops,
                m.errors,
                self.input.count,
                len(self.windows),
                pyhal.ticks_ms(),
                pyhal.heap_usage(),
                self.settings[2],
            )
        )
        data += " workspace=%d" % (self.workspace + 1)
        n, ms, slow = pyhal.gc_stats()
        data += " gc_count=%d gc_ms=%d gc_max=%d average_us=%d\n" % (
            n,
            ms,
            slow,
            1000 * self.total_ms // max(1, self.frames),
        )
        for a in self.windows:
            data += "\n%s %d %d %d %d %s %s" % (
                a.app,
                a.rect[0],
                a.rect[1],
                a.w,
                a.h,
                a.state,
                "active" if a is self.active() else "background",
            )
        return data + "\n"

    def logout(self):
        for a in self.windows:
            if getattr(a, "modified", False):
                self.raise_window(a)
                a.ask("Discard all unsaved changes and exit?", self.stop)
                return
        self.stop()

    def stop(self):
        self.running = False

    def route(self, a, e):
        e.target = a
        e.x -= a.rect[0]
        e.y -= a.rect[1]
        self.guard(a, a.route, e)

    def dispatch(self, e):
        a = self.active()
        if e.kind in ("KEY_DOWN", "KEY_UP", "TEXT_INPUT"):
            if e.kind == "KEY_DOWN":
                if e.key == "ESC" and (self.popup or self.error):
                    self.error = None
                    self.damage.add(self.back.bounds)
                    self.menu()
                    return
                if e.key == "SUPER":
                    self.menu(None if self.popup else "Apps")
                    return
                if e.alt and e.ctrl and e.key in ("LEFT", "RIGHT"):
                    self.switch((self.workspace + (1 if e.key == "RIGHT" else -1)) % 4, e.shift)
                    return
                if e.alt and e.key == "TAB" and self.local():
                    local = self.local()
                    self.menu()
                    self.raise_window(
                        local[(local.index(a) + (-1 if e.shift else 1)) % len(local)]
                        if a
                        else local[0]
                    )
                    return
                if e.alt and e.key == "F4" and a and not self.popup:
                    self.guard(a, a.close)
                    return
                if e.alt and a and e.key in ("UP", "LEFT", "RIGHT", "DOWN") and not self.popup:
                    self.guard(a, self.snap, a, e.key)
                    return
            if self.popup:
                self.menu_key(e)
                return
            if a and not self.popup and not self.error:
                self.route(a, e)
            return
        x, y = e.x, e.y
        hit = None
        for item in reversed(self.windows):
            if self.visible(item) and inside(item.rect, x, y):
                hit = item
                break
        if e.kind == "MOUSE_MOVE":
            self.shell_motion(x, y)
            self.damage.add((x - e.dx - 12, y - e.dy - 12, 36, 38))
            if self.hovered and self.hovered is not hit and self.hovered.hot:
                self.hovered.hot = None
                self.hovered.invalidate()
            self.hovered = hit
            self.shape = "arrow"
            if self.capture:
                obj, op, sx, sy, r = self.capture
                dx, dy = x - sx, y - sy
                if obj and op == "move" and not obj.maximized:
                    obj.unsnapped = None
                    obj.resize(r[0] + dx, r[1] + dy, r[2], r[3])
                elif obj and op == "size":
                    obj.unsnapped = None
                    self.shape = "resize"
                    self.guard(
                        obj,
                        obj.resize,
                        r[0],
                        r[1],
                        min(self.w - r[0], r[2] + dx),
                        min(self.work - r[1], r[3] + dy),
                    )
                elif obj and op == "client":
                    e.kind = "DRAG"
                    self.route(obj, e)
            elif hit and not self.popup:
                if (
                    x >= hit.rect[0] + hit.w - 16
                    and y >= hit.rect[1] + hit.h - 16
                    and not hit.maximized
                ):
                    self.shape = "resize"
                elif hit.spec[0] in ("pyedit", "pyterminal") and y > hit.rect[1] + 75:
                    self.shape = "text"
                self.route(hit, e)
            self.damage.add(self.cursor_rect())
            return
        if self.error:
            if e.kind == "MOUSE_DOWN":
                self.error = None
                self.damage.add(self.back.bounds)
            return
        if e.kind == "MOUSE_WHEEL":
            if hit and not self.popup and not self.capture and y >= hit.rect[1] + 38:
                self.route(hit, e)
            return
        if e.button == 2 and e.kind == "MOUSE_DOWN" and not hit:
            self.menu("Desktop", x, y)
            return
        if e.button != 1:
            return
        if e.kind == "MOUSE_DOWN":
            if self.popup or y < self.top or y >= self.work:
                self.shell_click(x, y)
                return
            if not hit:
                return
            if hit is not a:
                self.raise_window(hit)
            u, v = x - hit.rect[0], y - hit.rect[1]
            op = "client"
            if v < 38:
                if u >= hit.w - 43:
                    self.guard(hit, hit.close)
                    return
                if u >= hit.w - 81:
                    self.guard(hit, self.maximize, hit)
                    return
                if u >= hit.w - 118:
                    self.minimize(hit)
                    return
                self.input.clicked(e, ("title", hit))
                if e.double:
                    self.guard(hit, self.maximize, hit)
                    return
                op = "move"
            elif u >= hit.w - 16 and v >= hit.h - 16 and not hit.maximized:
                op = "size"
            self.capture = hit, op, x, y, hit.rect
            if op == "client":
                self.route(hit, e)
        elif self.capture:
            obj, op, sx, sy, r = self.capture
            self.capture = None
            if op == "move" and not obj.maximized:
                if y <= self.top:
                    self.guard(obj, self.maximize, obj)
                elif x < 3 or x >= self.w - 3:
                    self.guard(obj, self.snap, obj, "LEFT" if x < 3 else "RIGHT")
            if op == "client":
                self.route(obj, e)
                if hit is obj and abs(x - sx) + abs(y - sy) < 6 and obj in self.windows:
                    e.kind = "CLICK"
                    self.input.clicked(e, obj)
                    self.guard(obj, obj.route, e)

    def poll_serial(self):
        for _ in range(128):
            c = pyhal.serial_read()
            if c < 0:
                return
            if c in (10, 13):
                line, self.serial = self.serial, ""
                print()
                try:
                    status = run_line(line, self.context)
                    self.context.env["?"] = str(status)
                except Exception as err:
                    __import__("traceback").print_exception(err)
                if self.running:
                    print("pyos:%s$ " % self.context.fs.cwd, end="")
                return
            if c in (8, 127):
                self.serial = self.serial[:-1]
            elif c >= 32 and len(self.serial) < 1024:
                self.serial += chr(c)

    def loop(self, app):
        if app:
            self.launch(app)
        self.present(pyhal.ticks_ms())
        self.context.log.log("INFO", "PyCompositor presented framebuffer")
        self.context.log.log("INFO", "PyDesktop interactive")
        print("pyos:%s$ " % self.context.fs.cwd, end="")
        while self.running:
            self.context.scheduler.step()
            # Reclaim hidden and visible windows even if no redraw is pending.
            if self.windows:
                for pid, done in pyhal.pending():
                    if done:
                        for a in self.windows[:]:
                            if a.pid == pid:
                                if hasattr(a, "proc") and len(a.proc.windows) == 1:
                                    from kernel import processes

                                    p = processes.status(pid)
                                    if p[5]:
                                        print("App exited", a.app, p[5], p[10][-600:])
                                        self.failure(a.title + " exited (" + str(p[5]) + ")")
                                self.remove(a)
            self.input.drain(self)
            self.poll_serial()
            now = pyhal.ticks_ms()
            for a in self.windows[:]:
                if self.visible(a):
                    self.guard(a, a.update, now)
            self.present(pyhal.ticks_ms())
            pyhal.idle()
