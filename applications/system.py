import pyhal, gc, sys
from gui import ProgressBar, Layout
from gui.window import Window
from graphics import heading, bold, mono
from applications.calculator import calculate
from desktop.art import icon


class Calculator(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.expr = self.error = ""
        self.minimum = 420, 360

    def press(self, k):
        self.error = ""
        if k in ("=", "ENTER"):
            try:
                self.expr = calculate(self.expr)
            except ValueError as err:
                self.error = str(err)
        elif k in ("C", "c", "ESC"):
            self.expr = ""
        elif k in ("BACKSPACE", "Del"):
            self.expr = self.expr[:-1]
        elif len(k) == 1 and k in "1234567890.+-*/" and len(self.expr) < 48:
            self.expr += k
        self.invalidate()

    def key(self, k, e):
        self.press(k)

    def paint(self, s, t):
        s.text(s.w - 20, 60, self.error or self.expr[-24:] or "0", t.accent, heading, "right")
        w, h = (s.w - 28) // 4, (s.h - 118) // 5
        for i, k in enumerate(
            ["C", "Del", "/", "*", "7", "8", "9", "-", "4", "5", "6", "+", "1", "2", "3", "=", "0", "."]
        ):
            self.button(
                16 + i % 4 * w,
                104 + i // 4 * h,
                (w * 3 if k == "." else w) - 6,
                k,
                lambda k=k: self.press(k),
                h - 6,
                selected=k in ("+", "-", "*", "/", "="),
            )


class Monitor(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.minimum = 580, 465
        self.rows = []
        self.next = 0
        self.sample = 0
        self.previous_ticks = pyhal.user_ticks()
        self.sample_start = pyhal.ticks_ms()
        self.share = "..."
        self.top = 0
        self.selected = None

    def update(self, now):
        if now >= self.next:
            self.next = now + 500
            self.invalidate()

    def key(self, k, e):
        if k in ("DOWN", "UP"):
            self.top = max(0, min(len(self.rows) - 1, self.top + (1 if k == "DOWN" else -1)))
            self.selected = self.rows[self.top][0] if self.rows else None

    def select(self, pid):
        self.selected = pid
        self.invalidate()

    def manage(self, pid, done):
        from kernel import processes

        if done:
            pyhal.process_control(pid, True)
            self.selected = None
            self.invalidate()
        else:
            self.ask("Stop process %d?" % pid, lambda: processes.stop(pid))

    def paint(self, s, t):
        d = self.desktop
        self.scheduler = self.context.scheduler
        total, free, allocated, capacity = pyhal.memory()
        used = gc.mem_alloc()
        self.sample = pyhal.ticks_ms()
        if self.sample - self.sample_start >= 400:
            ticks = pyhal.user_ticks()
            self.share = "%d%%" % min(
                100, 1000 * (ticks - self.previous_ticks) // (self.sample - self.sample_start)
            )
            self.sample_start = self.sample
            self.previous_ticks = ticks
        self.stats = (total, free, allocated, used, d.memory(), self.scheduler.tasks[0].runs)
        s.text(20, 56, "System activity", t.ink, heading)
        s.text(
            s.w - 22,
            63,
            "UP %d s    /    User CPU %s" % (self.sample // 1000, self.share),
            t.muted,
            align="right",
        )
        for i, (name, val, maximum) in enumerate(
            (
                ("Physical memory", total - free, total),
                ("MicroPython heap", used, capacity),
                ("Graphics buffers", self.stats[4], capacity),
            )
        ):
            y = 102 + 49 * i
            s.text(20, y, name, t.ink, bold)
            s.text(s.w - 22, y, "%d / %d KiB" % (val // 1024, maximum // 1024), t.muted, mono, "right")
            ProgressBar((20, y + 25, s.w - 40, 8), val, maximum).draw(s, t)
        s.text(
            20,
            255,
            "Available %d KiB    /    Native allocator %d KiB" % (free // 1024, allocated // 1024),
            t.muted,
        )
        s.text(
            20,
            282,
            "%d windows    %d frames    %d regions    %d dropped input bytes"
            % (len(d.windows), d.frames, d.regions, d.input.drops),
            t.accent,
        )
        r = self.context.hw
        disks = [d for d in self.fs.disks.values() if not d.parent]
        dma = sum(end - start for _, k, start, end, _ in r.resources.items if k == "dma")
        drivers = set(d.driver for d in r.devices.values() if d.driver)
        cache = sum(len(d.cache) * d.sector for d in disks) + sum(
            len(v.table) for v in self.fs.mounts.values() if hasattr(v, "table")
        )
        irq = sum(pyhal.irqs(v) for v in r.interrupts.lines.values())
        s.text(
            20,
            309,
            "PCI %d    Drivers %d    Disks %d    Mounts %d    IRQs %d"
            % (len(r.pci), len(drivers), len(disks), len(self.fs.mounts), irq),
            t.ink,
        )
        s.text(
            20,
            334,
            "DMA %d KiB    Cache %d KiB    Reads %d    Writes %d    Errors %d"
            % (
                dma // 1024,
                cache // 1024,
                sum(x.reads for x in disks),
                sum(x.writes for x in disks),
                sum(x.errors for x in disks),
            ),
            t.muted,
            limit=s.w - 34,
        )
        s.rect(20, 365, s.w - 40, 1, t.border)
        self.rows = pyhal.processes()
        if self.rows:
            from kernel import processes

            self.top = min(self.top, len(self.rows) - 1)
            p = self.rows[self.top]
            for item in self.rows:
                if item[0] == self.selected:
                    p = item
            self.selected = p[0]
            done = p[2] in processes.DONE
            s.text(
                20,
                377,
                "Processes    /    %d total    /    PID %d" % (len(self.rows), self.selected),
                t.ink,
                bold,
            )
            self.button(
                s.w - 152,
                371,
                130,
                "Reap" if done else "End process",
                lambda: self.manage(p[0], done),
                selected=True,
            )
            for i, row in enumerate(self.rows[self.top :]):
                y = 407 + i * 34
                if y + 31 >= s.h:
                    break
                pid, name, state, slices, preempt = row[:5]
                self.button(
                    20, y, 80, str(pid), lambda pid=pid: self.select(pid), selected=self.selected == pid
                )
                s.text(114, y + 6, name[:17], t.ink, mono)
                s.text(265, y + 6, state, t.accent, mono)
                s.text(
                    s.w - 22,
                    y + 6,
                    "%d slices   %d preemptions" % (slices, preempt),
                    t.muted,
                    mono,
                    "right",
                )
            return
        self.selected = None
        self.top = 0
        s.text(20, 377, "Cooperative tasks", t.ink, bold)
        for i, a in enumerate(self.scheduler.tasks[self.top :]):
            if 432 + i * 22 >= s.h:
                break
            s.text(
                20,
                409 + i * 22,
                "%3d   %-22s %-12s %d runs" % (a.id, a.name, a.state, a.runs),
                t.ink,
                mono,
            )


class Settings(Window):
    options = (
        ("Wallpaper", ("Twilight", "Aurora", "Solid", "Flow")),
        ("Solid background", ("Ocean", "Pine", "Plum")),
        ("Application theme", ("Light", "Dark")),
        ("Pointer speed", ("1x", "2x", "3x")),
        ("Pointer color", ("White", "Gold")),
        ("Terminal palette", ("Midnight", "Mint", "Paper")),
        ("Calendar uptime", ("Hidden", "Visible")),
    )

    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.minimum = 565, 484

    def set_value(self, i, j):
        old = self.desktop.settings[i]
        self.desktop.settings[i] = j
        try:
            self.desktop.apply()
        except Exception:
            self.desktop.settings[i] = old
            self.desktop.apply(False)
            raise

    def paint(self, s, t):
        d = self.desktop
        s.text(20, 53, "Preferences", t.ink, heading)
        s.text(
            s.w - 20,
            60,
            (
                "Persistent   /   /home"
                if self.fs.persistent and not self.fs.persistent.ro
                else "Volatile   /   Resets on reboot"
            ),
            t.muted,
            align="right",
        )
        for i, (title, options) in enumerate(self.options):
            y = 100 + 43 * i
            s.text(22, y + 6, title, t.ink, bold)
            w = (s.w - 225) // len(options)
            for j, v in enumerate(options):
                self.button(
                    205 + j * w,
                    y,
                    w - 5,
                    v,
                    lambda i=i, j=j: self.set_value(i, j),
                    33,
                    d.settings[i] == j,
                )
        s.text(
            20,
            416,
            "%dx%d  %s    /    Mode selected at boot" % (d.w, d.h, ("RGB", "BGR")[d.format]),
            t.muted,
        )
        s.text(
            20,
            443,
            "PyOS "
            + pyhal.VERSION
            + "    /    "
            + pyhal.vendor()
            + "    /    "
            + self.fs.read("/sys/architecture").strip(),
            t.accent,
        )


class About(Window):
    def __init__(self, d, spec):
        super().__init__(d, spec)
        self.minimum = 544, 400

    def paint(self, s, t):
        icon(s, 6, 26, 65)
        s.text(84, 59, "PyOS " + pyhal.VERSION, t.ink, heading)
        s.text(85, 88, "PyDesktop   /   Workspace update", t.accent, bold)
        s.text(26, 130, "PyOS is an independent, bare-metal, Python-first operating system.", t.ink)
        runtime = "MicroPython %d.%d.%d" % sys.implementation.version[:3]
        entries = (
            ("Desktop", "PyDesktop   /   PyCompositor"),
            ("Platform", self.fs.read("/sys/architecture").strip() + "   /   " + pyhal.vendor()),
            ("Runtime", runtime),
            ("Available RAM", "%d KiB" % (pyhal.memory()[1] // 1024)),
            ("Display", "%d x %d" % pyhal.framebuffer()[:2]),
            ("Build", pyhal.BUILD_TYPE),
        )
        for i, (key, v) in enumerate(entries):
            s.text(26, 176 + i * 28, key, t.muted)
            s.text(188, 176 + i * 28, v, t.ink, bold)
        s.text(26, s.h - 42, "MIT   /   MicroPython   /   GNU-EFI   /   DejaVu fonts", t.muted)
