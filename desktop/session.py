import pyhal, gc, sys
from desktop.compositor import Compositor
from gui import Theme, Clipboard
from pyinput import Input, Event
from graphics import inside
from userspace.pyshell import run_line, dispatch

PREF = "/etc/desktop.conf"


class Desktop(Compositor):
    def __init__(self, context):
        super().__init__()
        from applications.registry import registry

        self.registry = registry
        self.context = context
        self.input = Input(self.w, self.h)
        self.clipboard = Clipboard()
        self.windows, self.tabs = [], []
        self.hovered = self.error = self.capture = self.popup = self.menu_name = None
        self.running = True
        self.serial = ""
        self.settings = [0, 0, 0, 0, 0, 0, 1]
        try:
            values = [int(v) for v in context.fs.read(PREF).split()]
            if (
                len(values) == 7
                and sum(1 for v, m in zip(values, (3, 3, 2, 3, 2, 3, 2)) if 0 <= v < m) == 7
            ):
                self.settings = values
        except (OSError, ValueError):
            pass
        self.apply(False)
        context.log.log(
            "INFO", "PyGraphics %dx%d stride %d format %d" % (self.w, self.h, self.stride, self.format)
        )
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

    def active(self):
        for a in reversed(self.windows):
            if not a.hidden:
                return a

    def focus(self, previous):
        current = self.active()
        for a, kind in ((previous, "FOCUS_LOST"), (current, "FOCUS_GAINED")):
            if a and a in self.windows and current is not previous:
                e = Event(kind, pyhal.ticks_ms())
                e.target = a
                self.guard(a, a.route, e)
        self.panel_dirty = True

    def raise_window(self, a):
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
            a.resize(0, 0, self.w, self.work)
        a.maximized = not a.maximized
        a.invalidate()

    def launch(self, name, path=None):
        try:
            if len(self.tabs) >= 8:
                raise ValueError("Eight windows are already open")
            spec = next(r for r in self.registry if r[0] == name)
            a = spec[-1](self, spec)
            w, h = spec[5]
            offset = (len(self.windows) % 5) * 30
            a.resize((self.w - w) // 2 + offset, (self.work - h) // 2 + offset, w, h)
            if path:
                a.open(path)
            prev = self.active()
            self.windows.append(a)
            self.tabs.append(a)
            a.state = "RUNNING"
            self.focus(prev)
            return a
        except Exception as err:
            sys.print_exception(err)
            self.failure(name + " launch failed: " + str(err))

    def failure(self, text):
        self.error = text
        self.damage.add(self.back.bounds)
        self.context.log.log("ERROR", text)

    def guard(self, a, fn, *args):
        try:
            fn(*args)
        except Exception as err:
            sys.print_exception(err)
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
                gc.mem_alloc(),
                self.settings[2],
            )
        )
        n, ms, slow = pyhal.gc_stats()
        data += " gc_count=%d gc_ms=%d gc_max=%d average_us=%d\n" % (
            n,
            ms,
            slow,
            1000 * self.total_ms // max(1, self.frames),
        )
        for a in self.windows:
            data += "\n%s %d %d %d %d %s %s" % (
                a.spec[0],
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
                if e.alt and e.key == "TAB" and self.tabs:
                    self.menu()
                    self.raise_window(
                        self.tabs[(self.tabs.index(a) + 1) % len(self.tabs)] if a else self.tabs[0]
                    )
                    return
                if e.alt and e.key == "F4" and a:
                    self.guard(a, a.close)
                    return
            if a and not self.popup and not self.error:
                self.route(a, e)
            return
        x, y = e.x, e.y
        hit = None
        for item in reversed(self.windows):
            if not item.hidden and inside(item.rect, x, y):
                hit = item
                break
        if e.kind == "MOUSE_MOVE":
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
                    obj.resize(r[0] + dx, r[1] + dy, r[2], r[3])
                elif obj and op == "size":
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
                if x >= hit.rect[0] + hit.w - 16 and y >= hit.rect[1] + hit.h - 16 and not hit.maximized:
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
        if e.button == 2 and e.kind == "MOUSE_DOWN" and not hit:
            self.menu("Desktop", x, y)
            return
        if e.button != 1:
            return
        if e.kind == "MOUSE_DOWN":
            if self.popup:
                name = self.menu_name
                mx, my, w, h = self.menu_rect
                self.menu()
                if inside(self.menu_rect, x, y) and y >= my + 48:
                    i = (y - my - 48) // (59 if name == "Apps" else 38)
                    entries = self.registry if name == "Apps" else self.choices
                    if i < len(entries):
                        key = entries[i][0 if name == "Apps" else 1]
                        if key == "logout":
                            self.logout()
                        elif key in ("reboot", "shutdown"):
                            dispatch([key], self.context)
                        else:
                            self.launch(key)
                return
            if y >= self.work:
                n = (x - 122) // self.tab_width()
                if x < 115:
                    self.menu("Apps")
                elif x >= self.w - 110:
                    self.menu("System")
                elif 0 <= n < len(self.tabs):
                    obj = self.tabs[n]
                    if obj is a:
                        self.minimize(obj)
                    else:
                        self.raise_window(obj)
                return
            if not hit:
                for i, spec in enumerate(self.registry):
                    if inside(self.tile(i), x, y):
                        self.input.clicked(e, i)
                        if e.double:
                            self.launch(spec[0])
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
                op = "move"
            elif u >= hit.w - 16 and v >= hit.h - 16 and not hit.maximized:
                op = "size"
            self.capture = hit, op, x, y, hit.rect
            if op == "client":
                self.route(hit, e)
        elif self.capture:
            obj, op, sx, sy, r = self.capture
            self.capture = None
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
                    sys.print_exception(err)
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
            self.input.drain(self)
            self.poll_serial()
            now = pyhal.ticks_ms()
            for a in self.windows[:]:
                if not a.hidden:
                    self.guard(a, a.update, now)
            self.present(pyhal.ticks_ms())
            pyhal.idle()
