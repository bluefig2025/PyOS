import pyhal
from graphics import Surface, Damage, clip, inside, bold, regular, heading
from desktop.art import landscape, cursor, icon, NIGHT, WHITE, MINT, COLORS


class Compositor:
    def __init__(self):
        self.w, self.h, self.stride, self.format = pyhal.framebuffer()
        if self.w < 800 or self.h < 600:
            raise RuntimeError("PyDesktop needs an 800x600 direct framebuffer")
        self.work = self.h - 52
        self.back = Surface(self.w, self.h)
        self.damage = Damage(self.back.bounds)
        self.panel = Surface(self.w, 52)
        self.popup = None
        self.cursor_visible = True
        self.shape = "arrow"
        self.last_frame = -30
        self.frames = self.presents = self.total_ms = self.max_ms = 0
        self.regions = self.copied = self.present_ms = 0
        self.second = -1

    def rebuild(self):
        self.wall = landscape(
            self.w, self.h, self.settings[0], (0x16315A, 0x205050, 0x402E57)[self.settings[1]]
        )
        self.cursors = {
            kind: cursor(kind, 0xFFDF72 if self.settings[4] else WHITE)
            for kind in ("arrow", "text", "resize")
        }
        for i, spec in enumerate(self.registry):
            x, y, w, h = self.tile(i)
            icon(self.wall, i, x + 29, y + 5)
            for d, c in ((1, NIGHT), (0, WHITE)):
                self.wall.text(x + 49 + d, y + 49 + d, spec[1], c, bold, "center")
        self.damage.add(self.back.bounds)
        for a in self.windows:
            a.invalidate()
        self.panel_dirty = True

    def tile(self, i):
        step = min(73, (self.work - 16) // 8)
        return 10, 10 + i * step if step < 73 else 18 + i * 73, 98, min(71, step)

    def cursor_rect(self):
        m = self.input.mouse
        return (m.x - 1, m.y - 1, 22, 24) if self.shape == "arrow" else (m.x - 11, m.y - 12, 22, 24)

    def tab_width(self):
        return min(130, (self.w - 332) // max(1, len(self.tabs)))

    def taskbar(self):
        s = self.panel
        s.fill(NIGHT)
        s.rect(0, 0, self.w, 1, 0x384866)
        s.round(10, 8, 102, 36, 0x264360 if not self.popup else 0x285474)
        for i in range(4):
            s.round(23 + 10 * (i % 2), 17 + 10 * (i // 2), 8, 8, MINT, 2)
        s.text(50, 16, "PyOS", WHITE, bold)
        width = self.tab_width()
        for i, a in enumerate(self.tabs):
            x = 122 + i * width
            active = a is self.active()
            if active:
                s.round(x, 7, width - 4, 38, 0x263954, 6)
            s.round(x + 9, 19, 13, 13, a.spec[4], 3)
            label = a.spec[1]
            if regular.width(label) > width - 35:
                label = label[: max(1, (width - 44) // 9)] + "."
            s.text(x + 29, 16, label, 0x9AAAC2 if a.hidden else WHITE, regular, limit=width - 31)
            s.rect(x + 7, 45, width - 18, 2, MINT if active else 0x516681)
        if self.settings[6] and len(self.tabs) < 7:
            s.text(
                self.w - 118,
                16,
                "up %02d:%02d" % (self.second // 60, self.second % 60),
                0xB9CEE6,
                regular,
                "right",
            )
        s.round(self.w - 104, 8, 94, 36, 0x22334D)
        s.text(self.w - 57, 16, "System", WHITE, bold, "center")
        self.panel_dirty = False
        self.damage.add((0, self.work, self.w, 52))

    def menu(self, name=None, x=0, y=0):
        if self.popup:
            self.damage.add(self.menu_rect)
        self.popup = None
        self.menu_name = name
        self.panel_dirty = True
        if not name:
            return
        if name == "Apps":
            w, h = 346, 52 + len(self.registry) * 59
            x, y = 10, self.work - h - 8
        else:
            self.choices = (
                (
                    ("About PyOS", "about"),
                    ("Settings", "pysettings"),
                    ("Exit desktop", "logout"),
                    ("Reboot", "reboot"),
                    ("Shut down", "shutdown"),
                )
                if name == "System"
                else (
                    ("Open terminal", "pyterminal"),
                    ("New document", "pyedit"),
                    ("Desktop settings", "pysettings"),
                    ("Exit desktop", "logout"),
                )
            )
            w, h = 226, 52 + len(self.choices) * 38
            if name == "System":
                x, y = self.w - w - 10, self.work - h - 8
            x, y = min(self.w - w, x), min(self.work - h, y)
        self.menu_rect = x, y, w, h
        s = self.popup = Surface(w, h)
        s.fill(NIGHT)
        s.outline(0, 0, w, h, 0x4B6284)
        s.text(
            18, 14, {"Apps": "Applications", "System": "System", "Desktop": "Desktop"}[name], MINT, bold
        )
        if name == "Apps":
            for i, spec in enumerate(self.registry):
                row = 48 + i * 59
                icon(s, i, 18, row + 5)
                s.text(73, row + 4, spec[1], WHITE, bold)
                s.text(73, row + 25, spec[2], 0xB8C8E2)
        else:
            for j, (label, _) in enumerate(self.choices):
                s.text(18, 57 + j * 38, label, WHITE)
        self.damage.add(self.menu_rect)

    def memory(self):
        return sum(
            len(s.data)
            for s in [self.wall, self.panel, self.back, self.popup] + [a.surface for a in self.windows]
            if s
        )

    def present(self, now):
        if self.settings[6] and self.second != now // 1000:
            self.second = now // 1000
            self.panel_dirty = True
        if now - self.last_frame < 30 or not (self.damage.rects or self.panel_dirty):
            return
        self.last_frame = now
        for a in self.windows[:]:
            if a.dirty and not a.hidden:
                self.guard(a, a.render)
        if self.panel_dirty:
            self.taskbar()
        regions, self.damage.rects = self.damage.rects, []
        cr = self.cursor_rect()
        s = self.back
        for r in regions:
            s.blit(self.wall, 0, 0, r)
            for a in self.windows:
                if a.hidden:
                    continue
                x, y, w, h = a.rect
                shadow = clip(r, (x + 4, y + 5, w, h))
                if shadow:
                    s.rect(*shadow, 0x0E1728)
                s.blit(a.surface, x, y, r)
            s.blit(self.panel, 0, self.work, r)
            if self.popup:
                s.blit(self.popup, self.menu_rect[0], self.menu_rect[1], r)
            if self.error:
                s.clip = r
                s.rect(self.w // 2 - 235, 48, 470, 70, 0x812E4B)
                s.text(self.w // 2 - 220, 58, self.error[:56] + "\nEscape to dismiss", WHITE, limit=430)
                s.clip = s.bounds
            if self.cursor_visible and clip(cr, r):
                s.clip = r
                for x, y, c in self.cursors[self.shape]:
                    s.pixel(cr[0] + x, cr[1] + y, c)
                s.clip = s.bounds
        self.frames += 1
        before = pyhal.ticks_ms()
        for x, y, w, h in regions:
            pyhal.present(s.data, x, y, w, h)
            self.copied += w * h * 4
        end = pyhal.ticks_ms()
        self.presents += 1
        self.regions += len(regions)
        self.present_ms += end - before
        self.total_ms += end - now
        self.max_ms = max(self.max_ms, end - now)
