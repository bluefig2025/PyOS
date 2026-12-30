"""Top panel, workspace switcher, launcher, calendar and application dock."""

import pyhal
from graphics import Surface, regular, bold, heading, inside, icons
from desktop.art import icon, NIGHT, WHITE
from desktop.clock import weekday, DAYS, MONTHS, month_days

BLUE = 0x8FB9FF
QUIET = 0xACBBD8
PANEL = 0x12182B
HOVER = 0x303C5C
EDGE = 0x526183
# Application indices follow the existing settings and launcher registry.
DOCK = (-1, 0, 1, 2, 3, 7, 5, 4)
TOP = 38


def symbol(s, name, x, y):
    s.sprite(x, y, 24 if name == "logo" else 18, icons.symbols[name])


class Shell:
    def setup_shell(self):
        self.top = TOP
        self.work = self.h - (76 if self.h < 680 else 90)
        self.panel = Surface(self.w, TOP)
        self.workspace = 0
        self.boot_date = pyhal.clock_start()
        self.date = None
        self.dock_hot = None
        self.panel_hot = None
        self.show_battery = False
        self.drawn_status = None
        self.menu_hot = -1
        self.dock_dirty = True
        self.dock = None
        self.dock_items = ()
        self.tip = None
        self.search = ""
        self.menu_name = None
        self.panel_dirty = True

    def local(self):
        return [a for a in self.tabs if a.workspace == self.workspace]

    def panel_target(self, x, y):
        if y >= TOP:
            return
        if x < 103:
            return "Apps"
        if 112 <= x < 240:
            return (x - 112) // 32
        if abs(x - self.w // 2) <= 100 and self.date:
            return "Calendar"
        if x > self.w - 54:
            return "System"
        if x > self.w - 94:
            return "pysettings"
        if self.show_battery and x > self.w - 186:
            return "Battery"
        if x > self.w - 186:
            return "pytop"

    def panel_status(self):
        battery = self.context.hw.battery.read()
        if battery.get("present"):
            return True, battery.get("capacity"), battery.get("online"), battery.get("critical")
        total, free, _, _ = pyhal.memory()
        return False, (total - free) * 100 // max(1, total), False, False

    def taskbar(self):
        s = self.panel
        s.fill(0x101526)
        s.rect(0, TOP - 1, self.w, 1, 0x283354)
        if self.panel_hot == "Apps" or self.menu_name == "Apps":
            s.round(6, 4, 93, 30, HOVER, 9)
        symbol(s, "logo", 12, 7)
        s.text(41, 10, "PyOS", WHITE, bold)
        symbol(s, "down", 84, 10)
        s.rect(104, 10, 1, 18, 0x36405A)
        for i in range(4):
            x = 112 + i * 32
            active = i == self.workspace
            occupied = any(a.workspace == i for a in self.windows)
            if active or self.panel_hot == i:
                s.round(x + 2, 6, 28, 26, 0x4266DF if active else HOVER, 8)
            elif occupied:
                s.round(x + 14, 29, 4, 4, BLUE, 2)
            s.text(x + 16, 10, str(i + 1), WHITE if active or occupied else QUIET, bold, "center")
        if self.date:
            y, m, d, h, minute = self.date
            label = "%s, %s %d    %02d:%02d" % (DAYS[weekday(y, m, d)], MONTHS[m - 1], d, h, minute)
            if self.panel_hot == "Calendar" or self.menu_name == "Calendar":
                s.round(self.w // 2 - 94, 4, 188, 30, HOVER, 9)
            s.text(self.w // 2, 10, label, WHITE, bold, "center")
        elif self.settings[6]:
            s.text(
                self.w // 2,
                10,
                "Up %02d:%02d" % (self.second // 60, self.second % 60),
                WHITE,
                bold,
                "center",
            )
        self.drawn_status = self.panel_status()
        self.show_battery, pct, online, critical = self.drawn_status
        if self.panel_hot == "pytop":
            s.round(self.w - 182, 4, 79, 30, HOVER, 9)
        if self.show_battery:
            x = self.w - 180
            color = 0x69EFCB if online else (
                0xFF9696 if critical or (pct is not None and pct <= 15) else WHITE)
            s.round(x, 12, 24, 14, color, 3)
            s.rect(x+24, 16, 2, 6, color)
            s.rect(x+2, 14, 20, 10, 0x101526)
            if pct:
                s.rect(x+3, 15, max(1, pct * 18 // 100), 8, color)
            s.text(x+30, 10, "%d%%" % pct if pct is not None else "?", color)
        else:
            symbol(s, "memory", self.w - 173, 10)
            s.text(self.w - 147, 10, "%d%%" % pct, WHITE)
        s.rect(self.w - 97, 10, 1, 18, 0x36405A)
        for i, (name, action) in enumerate((("gear", "pysettings"), ("power", "System"))):
            x = self.w - 79 + i * 40
            if self.panel_hot == action or self.menu_name == action:
                s.round(x - 7, 4, 33, 30, HOVER, 9)
            symbol(s, name, x, 10)
        self.panel_dirty = False
        self.damage.add((0, 0, self.w, TOP))

    def dock_item(self, x, y):
        if self.dock and inside(self.dock_rect, x, y):
            for i, u in self.dock_items:
                if u - 4 <= x - self.dock_rect[0] < u + 52:
                    return i

    def redraw_dock(self):
        if self.tip:
            self.damage.add(self.tip)
        self.tip = None
        tabs = self.local()
        order = DOCK + ((6,) if any(a.spec[0] == "about" for a in tabs) else ())
        if getattr(self, "x11", False):
            order += (9,)
        if any(a.app == "qt" for a in tabs):
            order += (8,)
        w, h = 56 * len(order) + 34, 66
        if self.dock:
            self.damage.add(self.dock_rect)
        if not self.dock or self.dock.w != w:
            self.dock = Surface(w, h)
        x, y = (self.w - w) // 2, self.h - h - (5 if self.h < 680 else 12)
        self.dock_rect = x, y, w, h
        s = self.dock
        # Composite a cached translucent plate against the actual wallpaper.
        s.blit(self.wall, -x, -y)
        s.layer(0, 0, w, h, 0x101629, 0, 202)
        s.rect(70, 15, 1, 36, 0x516080)
        self.dock_items = []
        for j, i in enumerate(order):
            u = 11 + 56 * j + (13 if j else 0)
            self.dock_items.append((i, u))
            hot = self.dock_hot == i and not self.popup
            if hot:
                s.round(u - 4, 3, 56, 57, 0x3A4968, 15)
                self.tip_text = "Applications" if i == -1 else self.registry[i][1]
                tw = bold.width(self.tip_text) + 28
                self.tip = (x + u + 24 - tw // 2, y - 41, tw, 32)
                self.damage.add(self.tip)
            icon(s, i, u, 6 if hot else 8)
            if i == -1:
                continue
            group = [a for a in tabs if a.spec is self.registry[i]]
            if group:
                width = 18 if self.active() in group else 6
                s.round(
                    u + 24 - width // 2,
                    59,
                    width,
                    3,
                    0x8BDFFF if self.active() in group else QUIET,
                    2,
                )
                if len(group) > 1:
                    s.round(u + 32, 2, 19, 19, 0x495CEC, 9)
                    s.text(u + 41, 3, str(len(group)), WHITE, bold, "center")
        self.dock_dirty = False
        self.damage.add(self.dock_rect)

    def activate_dock(self, i):
        if i == -1:
            self.menu("Apps")
            return
        apps = [a for a in self.local() if a.spec is self.registry[i]]
        if not apps:
            self.launch(self.registry[i][0])
        elif self.active() not in apps:
            self.raise_window(apps[-1])
        elif len(apps) == 1:
            self.minimize(apps[0])
        else:
            self.raise_window(apps[(apps.index(self.active()) + 1) % len(apps)])

    def shell_motion(self, x, y):
        panel = self.panel_target(x, y)
        dock = self.dock_item(x, y) if not self.popup and not self.capture else None
        if panel != self.panel_hot:
            self.panel_hot = panel
            self.panel_dirty = True
        if dock != self.dock_hot:
            self.dock_hot = dock
            self.dock_dirty = True
        if self.popup:
            idx = self.menu_index(x, y)
            if idx is not None and idx != self.menu_hot:
                self.menu_hot = idx
                self.draw_menu()

    def menu(self, name=None, x=0, y=0):
        if self.popup:
            self.damage.add(self.menu_extent())
        self.popup = None
        self.menu_name = name
        self.panel_dirty = self.dock_dirty = True
        self.dock_hot = None
        self.menu_hot = 0
        self.capture = None
        if not name:
            return
        if name == "Apps":
            self.columns = 5 if len(self.registry) > 9 else 4
            w, h = self.columns * 135 + 40, 356
            x, y = (self.w - w) // 2, self.top + (self.work - self.top - h) // 2
            self.search = ""
        elif name == "Calendar":
            w, h = 322, 320
            x, y = (self.w - w) // 2, TOP + 8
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
            if name=="System" and getattr(self,"x11",False):
                self.choices=self.choices[:2]+(("System tools","tools"),)+self.choices[2:]
            if name=="Tools":
                from desktop.tools import TOOLS
                self.choices=tuple((label,key) for key,label in TOOLS.items())
                x,y=self.w-260,TOP+8
            w, h = 250, 60 + len(self.choices) * 39
            if name == "System":
                x, y = self.w - w - 10, TOP + 8
            x, y = max(8, min(self.w - w - 8, x)), max(TOP + 6, min(self.work - h, y))
        self.menu_rect = x, y, w, h
        self.popup = Surface(w, h)
        self.draw_menu()

    def menu_extent(self):
        x, y, w, h = self.menu_rect
        return x - 16, y - 16, w + 32, h + 32

    def menu_index(self, x, y):
        u, v, w, h = self.menu_rect
        for j, (r, key) in enumerate(self.menu_hits):
            if inside(r, x - u, y - v):
                return j

    def draw_menu(self):
        s = self.popup
        s.fill(PANEL)
        self.menu_hits = []
        if self.menu_name == "Apps":
            s.round(24, 23, s.w - 48, 44, 0x232E4B, 13)
            symbol(s, "search", 40, 36)
            s.text(
                70,
                36,
                self.search or "Search applications",
                WHITE if self.search else QUIET,
                limit=s.w - 165,
            )
            s.text(s.w - 43, 36, "Esc", QUIET, regular, "right")
            for i, spec in enumerate(self.registry):
                if self.search.lower() not in " ".join(spec[:4]).lower():
                    continue
                j = len(self.menu_hits)
                if spec[0] == "qt" and j == 8 and self.columns == 4:
                    self.menu_hits.append(((24, 314, 184, 36), spec[0]))
                    s.round(24, 315, 182, 32, 0x275351 if j == self.menu_hot else 0x1C3844, 10)
                    s.text(115, 323, "Qt  /  Fingerprint", 0x70E3C6, bold, "center")
                    continue
                x, y = 22 + j % self.columns * 135, 82 + j // self.columns * 111
                self.menu_hits.append(((x, y, 130, 104), spec[0]))
                if j == self.menu_hot:
                    s.layer(x, y, 130, 104, 0x29395B, 15, 255, 0, 0x4D6593)
                icon(s, i, x + 41, y + 12)
                s.text(x + 65, y + 71, spec[1], WHITE, bold, "center")
            if not self.menu_hits:
                s.text(s.w // 2, 174, "No applications found", QUIET, bold, "center")
            s.rect(24, 310, s.w - 48, 1, 0x323D59)
            if len(self.registry) == 8:
                s.text(26, 323, "Workspace %d" % (self.workspace + 1), BLUE, bold)
            if self.menu_hits:
                key = self.menu_hits[self.menu_hot][1]
                desc = next(r[2] for r in self.registry if r[0] == key)
                s.text(s.w - 26, 323, desc, QUIET, regular, "right")
        elif self.menu_name == "Calendar":
            y, m, today, _, _ = self.date
            s.text(22, 18, MONTHS[m - 1] + " " + str(y), WHITE, heading)
            for i, label in enumerate(DAYS):
                s.text(41 + 40 * i, 62, label, QUIET, regular, "center")
            start = weekday(y, m, 1)
            for n in range(1, month_days(y, m) + 1):
                p = start + n - 1
                x, v = 41 + 40 * (p % 7), 93 + 31 * (p // 7)
                if n == today:
                    s.round(x - 15, v - 5, 30, 28, 0x4266DF, 10)
                s.text(x, v, str(n), WHITE, bold if n == today else regular, "center")
            if self.settings[6]:
                s.text(
                    22,
                    286,
                    "Uptime   %dh %02dm" % (self.second // 3600, self.second // 60 % 60),
                    BLUE,
                )
        else:
            s.text(22, 18, self.menu_name, BLUE, bold)
            for j, (label, key) in enumerate(self.choices):
                r = (10, 48 + 39 * j, s.w - 20, 37)
                self.menu_hits.append((r, key))
                if j == self.menu_hot:
                    s.round(*r, HOVER, 9)
                s.text(23, r[1] + 10, label, 0xFFA1B1 if key == "shutdown" else WHITE)
        self.damage.add(self.menu_extent())

    def menu_key(self, e):
        if self.menu_name == "Apps":
            if e.kind == "TEXT_INPUT" and len(self.search) < 36:
                self.search += e.text
            elif e.kind == "KEY_DOWN" and e.key == "BACKSPACE":
                self.search = self.search[:-1]
            else:
                return self.navigate(e, self.columns)
            self.menu_hot = 0
            self.draw_menu()
        else:
            self.navigate(e, 1)

    def navigate(self, e, step):
        if e.kind != "KEY_DOWN" or not self.menu_hits:
            return
        if e.key == "ENTER":
            self.choose(self.menu_hot)
        elif e.key in ("LEFT", "RIGHT", "UP", "DOWN", "TAB"):
            shift = {"LEFT": -1, "RIGHT": 1, "UP": -step, "DOWN": step, "TAB": 1}[e.key]
            self.menu_hot = (self.menu_hot + shift) % len(self.menu_hits)
            self.draw_menu()

    def choose(self, index):
        key = self.menu_hits[index][1] if index is not None else None
        self.menu()
        if key=="tools":self.menu("Tools")
        elif key == "logout":
            self.logout()
        elif key in ("reboot", "shutdown"):
            from userspace.pyshell import dispatch

            dispatch([key], self.context)
        elif key:
            self.launch(key)

    def shell_click(self, x, y):
        if self.popup:
            if self.menu_name == "Calendar" and inside(self.menu_rect, x, y):
                return
            self.choose(self.menu_index(x, y))
        elif y < TOP:
            target = self.panel_target(x, y)
            if isinstance(target, int):
                self.switch(target)
            elif target in ("Apps", "Calendar", "System"):
                self.menu(target)
            elif target == "Battery":
                self.launch("pysettings", "battery" if self.qt else None)
            elif target:
                self.launch(target)
        else:
            i = self.dock_item(x, y)
            if i is not None:
                self.activate_dock(i)
