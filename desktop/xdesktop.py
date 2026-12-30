"""Full-screen X.Org session. Only the display owner can submit root frames."""

import struct
import pyhal
from desktop.session import Desktop
from desktop.xcursor import XPointer
from desktop.qt import QtWindow, exchange
from desktop.client import Snapshot
from desktop.clock import current
from graphics import Surface, bold
from kernel import elf, processes
from pyinput import Event


class Service:
    """A fixed, per-launch capability. File I/O and terminals use guest syscalls."""

    external_surface = True
    monitor = QtWindow.monitor
    inventory = QtWindow.inventory
    session = tracked = modified = None

    def __init__(self, d, proc, name):
        self.desktop, self.context, self.fs = d, d.context, d.context.fs
        self.pid, self.app = proc.pid, name

    def request(self, op, args):
        if op == "display" and self.app == "pysettings":
            return self.desktop.display.request(self.pid, *args)
        if op in ("install", "useradd", "groupadd"):
            from desktop.tools import operation

            return operation(self, op, args)
        if op in ("hostname", "toggle") and self.desktop.server.uid == 0:
            return QtWindow.request(self, op, args)
        if op not in (
            "config",
            "system",
            "modified",
            "settings",
            "disk",
            "monitor",
            "manage",
            "inventory",
            "launch",
            "volume",
        ):
            raise PermissionError("Requires the administrator console")
        if op == "manage":
            target = elf.running.get(args[0])
            if (
                not target or target.uid != self.desktop.server.uid
                or target is self.desktop.server or target.parent
                or (target.uid == 0 and target.pid not in self.desktop.clients)
            ):
                raise PermissionError("Protected process")
        return QtWindow.request(self, op, args)


class XDesktop(Desktop):
    x11 = True
    server = None

    def __init__(self, context):
        from desktop.display import Display

        # Only the firmware launch mode selects the guest desktop account.
        self.app_user = "root" if pyhal.input_info()[3] == 3 else "user"
        self.display = Display(self, context)
        self.pointer = XPointer()
        self.layers = set()
        super().__init__(context)
        self.events = []
        self.clients = {}
        self.command = 0
        self.selected = 0
        self.started = False
        self.locked = context.fs.exists("/etc/shadow")
        self.greeter = None

    def rebuild(self):
        # The X server owns all mapped client surfaces, including their damage.
        old = self.windows
        self.windows = []
        try:
            super().rebuild()
        finally:
            self.windows = old
        self.layers.update((0, 1, 2))

    def memory(self):
        return sum(
            len(s.data) for s in (self.wall, self.back, self.panel, self.dock, self.popup) if s
        )

    def info(self):
        p = self.pointer
        return (
            "X.Org DISPLAY=:0 WM=PyOS XFixes=%d position=%d,%d shape=%dx%d hotspot=%d,%d\n"
            % (p.serial, p.x, p.y, p.w, p.h, p.xhot, p.yhot)
        ) + super().info()

    def active(self):
        return next((a for a in self.windows if a.xid == self.selected), None)

    def switch(self, index, carry=False):
        self.workspace = index
        self.command = -1 - index
        self.panel_dirty = self.dock_dirty = True

    def activate_dock(self, index):
        if index < 0:
            return self.menu("Apps")
        candidates = [a for a in self.local() if a.spec is self.registry[index]]
        if candidates:
            active = self.active()
            a = (
                candidates[(candidates.index(active) + 1) % len(candidates)]
                if active in candidates
                else candidates[-1]
            )
            self.command = a.xid
        else:
            self.launch(self.registry[index][0])

    def launch(self, name, path=None, argv=None, exe=elf.EXE):
        spec = next((s for s in self.registry if s[0] == name), self.registry[8])
        from desktop.tools import TOOLS

        if self.locked and name != "pygreeter":
            raise PermissionError("Sign in first")
        if name == "pygreeter":
            spec = (name, "Sign in", "", "System", 0x69EFCB, (380, 165), None)
        if name in TOOLS:
            spec = (name, TOOLS[name], "", "System", 0x69EFCB, (710, 485), None)
        builtin = argv is None and name != "qt"
        if argv is None:
            argv = (
                ["-m", "xapp", name, path or "", *map(str, spec[5])] if builtin else ["-m", "pulse"]
            )
        proc = elf.create(argv, self.context, name=name, exe=exe, user=self.app_user)
        proc.cwd = proc.home
        if builtin:
            proc.xservice = Service(self, proc, name)
            if proc.uid == 0 and name in ("pyusers", "pyservices", "pypackages"):
                proc.xservice.authorized = True
            proc.windows = {1: proc.xservice}
        self.clients[proc.pid] = (proc, spec)
        return proc

    def logout(self):
        if any(
            getattr(getattr(p, "xservice", None), "modified", False)
            for p, _ in self.clients.values()
        ):
            self.context.log.log("WARN", "Close modified editors before logging out")
            for a in self.windows:
                if a.app == "pyedit" and self.selected != a.xid:
                    self.command = a.xid
            return
        self.running = False

    def shutdown_session(self):
        self.display.shutdown()
        for pid in list(self.clients):
            processes.discard(pid)
        if self.server:
            processes.discard(self.server.pid)
        self.windows.clear()

    def dispatch(self, e):
        if e.kind == "MOUSE_WHEEL":
            # X11 wheel clicks are matched press/release pairs. Reserve both
            # slots together so a full queue cannot leave a button down.
            code = (5 if e.dy > 0 else 4) if e.dy else (7 if e.dx > 0 else 6)
            for _ in range(abs(e.dy or e.dx)):
                if len(self.events) > 126:
                    break
                self.events.extend(((4, code, e.x, e.y), (5, code, e.x, e.y)))
            return
        kind = {"KEY_DOWN": 2, "KEY_UP": 3, "MOUSE_DOWN": 4, "MOUSE_UP": 5, "MOUSE_MOVE": 6}.get(
            e.kind
        )
        if not kind:
            return
        if kind == 6 and self.events and self.events[-1][0] == 6:
            self.events.pop()
        if kind < 4:
            code = {
                284: 104,
                285: 105,
                309: 106,
                312: 108,
                327: 110,
                328: 111,
                329: 112,
                331: 113,
                333: 114,
                335: 115,
                336: 116,
                337: 117,
                338: 118,
                339: 119,
                347: 133,
                348: 134,
                349: 135,
            }.get(e.code, e.code + 8)
        else:
            code = {1: 1, 2: 3, 4: 2}.get(e.button, 0)
        if len(self.events) < 128:
            self.events.append((kind, code, e.x, e.y))

    def menu(self, *args):
        super().menu(*args)
        self.layers.add(3)

    def draw_menu(self):
        super().draw_menu()
        self.layers.add(3)

    def shell_event(self, kind, x, y, detail):
        if self.locked:
            return
        if kind == 6:
            self.shell_motion(x, y)
        elif kind == 4:
            if detail == 3:
                self.menu("Desktop", x, y)
            elif detail == 1:
                self.shell_click(x, y)
        elif kind == 2:
            if detail in (0xFFEB, 0xFFEC):
                self.menu(None if self.popup else "Apps")
            elif detail == 0xFF1B:
                self.menu()
            elif self.popup:
                keys = {
                    0xFF08: "BACKSPACE",
                    0xFF0D: "ENTER",
                    0xFF09: "TAB",
                    0xFF51: "LEFT",
                    0xFF52: "UP",
                    0xFF53: "RIGHT",
                    0xFF54: "DOWN",
                }
                ev = Event("KEY_DOWN", 0)
                if 32 <= detail < 127:
                    ev.kind, ev.text = "TEXT_INPUT", chr(detail)
                ev.key = keys.get(detail, "")
                self.menu_key(ev)
        elif kind == 10:
            self.launch("pyterminal")
        elif kind == 11:
            self.switch(detail)
        elif kind == 12:
            self.menu()

    def layer(self, proc, ptr, size):
        now = pyhal.ticks_ms()
        if now // 1000 != self.second:
            self.second = now // 1000
            stamp = current(self.boot_date, self.second)
            if stamp != self.date or (not stamp and self.settings[6]):
                self.date = stamp
                self.panel_dirty = True
                if self.menu_name == "Calendar":
                    self.draw_menu()
            if self.panel_status() != self.drawn_status:
                self.panel_dirty = True
        if self.panel_dirty:
            self.taskbar()
            self.layers.add(1)
        if self.dock_dirty:
            self.redraw_dock()
            self.layers.add(2)
        self.damage.rects.clear()
        if not self.layers:
            return 0
        i = min(self.layers)
        self.layers.remove(i)
        s = (self.wall, self.panel, self.dock, self.popup)[i]
        x, y = (0, 0) if i < 2 or not s else (self.dock_rect if i == 2 else self.menu_rect)[:2]
        if s and len(s.data) + 24 > size:
            return -22
        proc.put(
            ptr, struct.pack("<6i", i, x, y, s.w if s else 0, s.h if s else 0, self.settings[4])
        )
        if s:
            proc.put(ptr + 24, s.data)
        return 1

    def records(self, raw, active):
        rows = []
        for xid, pid, ws, hidden, x, y, w, h in struct.iter_unpack("<8i", raw):
            spec = self.clients[pid][1] if pid in self.clients else self.registry[8]
            rows.append(
                Snapshot(
                    xid=xid,
                    pid=pid,
                    spec=spec,
                    app=(
                        spec[0]
                        if pid in self.clients and self.clients[pid][0].exe == elf.EXE
                        else "x11"
                    ),
                    workspace=ws,
                    hidden=hidden,
                    state="HIDDEN" if hidden else "RUNNING",
                    rect=(x, y, w, h),
                    w=w,
                    h=h,
                )
            )
        # Moving a window only changes the last four fields of its record.
        state = active, tuple((r.xid, r.pid, r.workspace, r.hidden) for r in rows)
        if state != getattr(self, "_panel_windows", None):
            self._panel_windows = state
            self.panel_dirty = self.dock_dirty = True
        self.windows = self.tabs = rows
        self.selected = active

    def exchange(self, p, op, a, b, c, d, e, f):
        if op == 610:
            if self.locked:
                return -13
            if p.uid != self.server.uid:
                return -13
            name = p.string(a)
            from desktop.tools import TOOLS

            if name not in TOOLS and name not in (s[0] for s in self.registry if s[0] != "qt"):
                return -22
            path = (
                p.path(b) if b and name in ("pyfiles", "pyedit", "pyimage", "pyarchive") else None
            )
            if name == "pybrowser" and b:
                path = p.string(b)
                if path.startswith(("/", "./", "../")):
                    path = p.path(b)
            return self.launch(name, path).pid
        if p is not self.server:
            if op == 605 and hasattr(p, "xservice"):
                return exchange(p, op, a, b, c, d)
            return -1
        if op == 606:
            if not a and not b:
                return self.display.acknowledge(c, d, e)
            target = self.display.pending or (self.w, self.h)
            raw = struct.pack("<ii", *target) + b"".join(
                struct.pack("<4i", *ev) for ev in self.events
            )
            if len(raw) > b:
                return -22
            p.put(a, raw)
            count = len(self.events)
            self.events.clear()
            return count
        if op == 607:
            return self.layer(p, a, b)
        if op == 608:
            try:
                self.shell_event(a, b, c, d)
            except Exception as err:
                self.context.log.log("WARN", str(err))
            cmd, self.command = self.command, 0
            return 1 - cmd if cmd < 0 else cmd
        if op == 609:
            if b > 64:
                return -22
            self.records(p.get(a, b * 32), c)
            return 0
        if op == 601:
            if not 1 <= b <= self.w:
                return -22
            s = Surface(b, 32)
            s.fill((0x101526 if self.settings[2] else 0x1C2743) if d else 0x39435D)
            s.text(12, 7, p.string(c)[:96], 0xFAFAFF, bold, limit=max(1, b - 110))
            for i, label in enumerate(("×", "□", "–")):
                x = b - 17 - 32 * i
                if not i:
                    s.round(x - 11, 5, 22, 22, 0x566886, 11)
                if i == 1:
                    s.outline(x - 5, 11, 10, 10, 0xFFFFFF)
                elif i == 2:
                    s.rect(x - 5, 16, 10, 1, 0xFFFFFF)
                else:
                    for j in range(-4, 5):
                        s.pixel(x + j, 16 + j, 0xFFFFFF)
                        s.pixel(x + j, 16 - j, 0xFFFFFF)
            p.put(a, s.data)
            return 0
        x, y = f & 65535, f >> 16
        if op != 602 or not (0 < b <= self.w - x and 0 < c <= self.h - y):
            return -22
        start = pyhal.ticks_ms()
        previous = self.pointer.rect
        changed = self.pointer.update(p, d, e, self.back.bounds)
        damage = None
        flags = None
        if a:
            damage = (x, y, b, c)
            flags = self.pointer.capture(p.pid, a, self.back, damage, not self.frames)
            self.frames += 1
        elif not changed:
            return 0
        regions, copied = self.pointer.present(self.back, damage, previous, changed, flags)
        self.presents += 1
        self.regions += regions
        self.copied += copied
        elapsed = pyhal.ticks_ms() - start
        self.max_ms = max(elapsed, self.max_ms)
        self.total_ms += elapsed
        self.present_ms += elapsed
        return 0

    def loop(self, app):
        f = self.context.fs
        if not f.exists("/tmp/.X11-unix"):
            f.mkdir("/tmp/.X11-unix")
        f.node("/tmp/.X11-unix").mode = 0o1777
        self.server = elf.create(
            ["--desktop", str(self.w), str(self.h)] + (["--randr"] if self.display.modes else []),
            self.context,
            "PyWM",
            "/bin/xsession",
            user=self.app_user,
        )
        while self.running:
            self.context.scheduler.step()
            if self.server.pid not in elf.running:
                raise RuntimeError(
                    "X.Org stopped " + repr(processes.status(self.server.pid)[10][-500:])
                )
            if not self.frames:
                pyhal.idle()
                continue
            if not self.started:
                self.started = True
                self.context.log.log("INFO", "X.Org :0 root presented framebuffer")
                self.context.log.log("INFO", "PyDesktop interactive")
                if app and not self.locked:
                    self.launch(app)
                print("pyos:%s$ " % f.cwd, end="")
            for pid in list(self.clients):
                if pid not in elf.running:
                    self.clients.pop(pid)
                    try:
                        status = processes.status(pid)
                        if status[5]:
                            print("App exited", pid, status[5], status[10][-450:])
                        processes.reap(pid)
                    except (ValueError, OSError):
                        pass
            if self.locked:
                marker = "/run/pyinit/signed-in"
                if self.greeter and f.exists(marker) and f.read(marker) == str(self.greeter.pid):
                    f.remove(marker)
                    self.locked = False
                    self.context.log.log("INFO", "Desktop session authenticated")
                elif not self.greeter or self.greeter.pid not in elf.running:
                    self.greeter = self.launch("pygreeter")
                    self.greeter.xservice.authorized = True
            self.display.tick()
            self.input.drain(self)
            self.poll_serial()
            # A client that exhausted its quantum already has more work.
            # Pump input every pass, sleep only when the run queue drained.
            if not elf.ready:
                pyhal.idle()
