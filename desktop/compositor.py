import pyhal
from graphics import Surface, Damage, clip, bold
from desktop.art import landscape, cursor, NIGHT, WHITE
from desktop.shell import Shell, EDGE
from desktop.clock import current


class Compositor(Shell):
    def __init__(self):
        self.w, self.h, self.stride, self.format = pyhal.framebuffer()
        if self.w < 800 or self.h < 600:
            raise RuntimeError("PyDesktop needs an 800x600 direct framebuffer")
        self.setup_shell()
        self.back = Surface(self.w, self.h, getattr(self, "scanout_buffer", None))
        self.damage = Damage(self.back.bounds)
        self.popup = None
        self.cursor_visible = True
        self.shape = "arrow"
        self.last_frame = -30
        self.frames = self.presents = self.total_ms = self.max_ms = 0
        self.regions = self.copied = self.present_ms = 0
        self.second = -1

    def rebuild(self):
        background = [2, 0] if getattr(pyhal,"boot_info",lambda:(0,))()[0] & 2 else self.settings[:2]
        if getattr(self, "background", None) != background:
            self.wall = landscape(
                self.w, self.h, background[0],
                (0x16315A, 0x205050, 0x402E57)[background[1]],
                getattr(self, "wall_buffer", None),
            )
            self.background = background
        self.cursors = {
            kind: cursor(kind, 0xFFDF72 if self.settings[4] else WHITE)
            for kind in (() if getattr(self, "x11", False) else ("arrow", "text", "resize"))
        }
        self.damage.add(self.back.bounds)
        for a in self.windows:
            a.invalidate()
        self.panel_dirty = self.dock_dirty = True

    def cursor_rect(self):
        m = self.input.mouse
        return (m.x - 1, m.y - 1, 22, 24) if self.shape == "arrow" else (m.x - 11, m.y - 12, 22, 24)

    def memory(self):
        return sum(
            len(s.data)
            for s in [self.wall, self.panel, self.back, self.popup, self.dock]
            + [a.surface for a in self.windows]
            if s
        )

    def present(self, now):
        if self.second != now // 1000:
            self.second = now // 1000
            if self.panel_status() != self.drawn_status:
                self.panel_dirty = True
            stamp = current(self.boot_date, self.second)
            if stamp != self.date or (not stamp and self.settings[6]):
                self.date = stamp
                self.panel_dirty = True
                if self.menu_name == "Calendar":
                    self.draw_menu()
        if now - self.last_frame < 16 or not (self.damage.rects or self.panel_dirty or self.dock_dirty):
            return
        self.last_frame = now
        for a in self.windows[:]:
            if a.dirty and self.visible(a):
                self.guard(a, a.render)
        if self.panel_dirty:
            self.taskbar()
        if self.dock_dirty:
            self.redraw_dock()
        regions, self.damage.rects = self.damage.rects, []
        cr = self.cursor_rect()
        s = self.back
        active = self.active()
        for r in regions:
            s.clip = r
            # For updates wholly within an opaque client, skip every layer below it.
            start = 0
            for i in range(len(self.windows) - 1, -1, -1):
                a = self.windows[i]
                if not self.visible(a):
                    continue
                x, y, w, h = a.rect
                inset = 0 if a.maximized else 15
                if (
                    r[0] >= x + inset
                    and r[1] >= y + inset
                    and r[0] + r[2] <= x + w - inset
                    and r[1] + r[3] <= y + h - inset
                ):
                    s.blit(a.surface, x, y)
                    start = i + 1
                    break
            else:
                s.blit(self.wall, 0, 0)
            for i in range(start, len(self.windows)):
                a = self.windows[i]
                if not self.visible(a) or not clip(a.extent(), r):
                    continue
                x, y, w, h = a.rect
                if a.maximized:
                    s.blit(a.surface, x, y)
                else:
                    s.layer(
                        x,
                        y,
                        w,
                        h,
                        a.surface.data,
                        14,
                        255,
                        16 if a is active else 10,
                        self.theme.focus if a is active else self.theme.border,
                    )
            s.blit(self.panel, 0, 0)
            if clip(r, self.dock_rect):
                s.layer(*self.dock_rect, self.dock.data, 21, 255, 0, EDGE)
            if self.tip:
                x, y, w, h = self.tip
                s.layer(x, y, w, h, NIGHT, 10, 245, 0, EDGE)
                s.text(x + w // 2, y + 7, self.tip_text, WHITE, bold, "center")
            if self.popup and clip(r, self.menu_extent()):
                s.layer(*self.menu_rect, self.popup.data, 19, 255, 16, EDGE)
            if self.error:
                s.round(self.w // 2 - 235, 48, 470, 70, 0x812E4B, 12)
                s.text(self.w // 2 - 220, 58, self.error[:56] + "\nEscape to dismiss", WHITE, limit=430)
            if self.cursor_visible and clip(cr, r):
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
