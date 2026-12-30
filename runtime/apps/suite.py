"""PyOS desktop clients. Qt owns widget rendering, input and layout."""

import ctypes
import json
import os
import stat
from PySide6.QtCore import Qt, QTimer, qVersion
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QPushButton,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGridLayout,
    QTreeWidget,
    QTreeWidgetItem,
    QHeaderView,
    QGroupBox,
    QRadioButton,
    QButtonGroup,
    QComboBox,
    QProgressBar,
    QStackedWidget,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QAbstractItemView,
)
from PySide6 import __version__

call = ctypes.CDLL(None).syscall
call.restype = ctypes.c_long
call.argtypes = [ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_long]
message = ctypes.create_string_buffer(524288)


def rpc(op, *args):
    data = json.dumps([op, args]).encode()
    message.value = data
    n = call(605, message, len(data), len(message), 1)
    if n <= 0:
        raise RuntimeError("Desktop service unavailable (%d)" % n)
    ok, result = json.loads(message.raw[:n])
    if not ok:
        raise RuntimeError(result)
    return result


def button(text, fn, icon=None):
    b = QPushButton(text)
    if icon:
        b.setIcon(QApplication.style().standardIcon(icon))
    b.clicked.connect(lambda checked=False: fn())
    return b


def row(parent, *widgets):
    layout = QHBoxLayout()
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    parent.addLayout(layout)
    return layout


def grid(columns):
    table = QTreeWidget()
    table.setHeaderLabels(columns)
    table.setRootIsDecorated(False)
    table.setAlternatingRowColors(True)
    table.setUniformRowHeights(True)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    for i in range(len(columns) - 1):
        table.header().setSectionResizeMode(i, QHeaderView.ResizeToContents)
    return table


class App(QWidget):
    def __init__(self, title):
        super().__init__()
        self.setWindowTitle(title)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 14, 14, 12)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.timer = QTimer(self)

    def attempt(self, fn):
        try:
            fn()
        except Exception as error:
            self.status.setText(str(error))

    def action(self, title, fn, icon=None):
        return button(title, lambda: self.attempt(fn), icon)

    def shortcut(self, key, fn):
        QShortcut(QKeySequence(key), self, activated=lambda: self.attempt(fn))

    def repeat(self, interval, fn):
        self.timer.timeout.connect(lambda: self.attempt(fn))
        self.timer.start(interval)

    def foot(self):
        self.box.addWidget(self.status)


def size(n):
    return f"{n / 1048576:,.1f} MiB"


class Settings(App):
    def __init__(self, path):
        super().__init__("Settings")
        values, w, h, cpus, version, nic, memory, up, name = rpc("config")
        vendor, arch, persistent, build, _ = rpc("system")
        self.values = values
        self.saved = values.copy()
        split = QHBoxLayout()
        self.box.addLayout(split, 1)
        left = QVBoxLayout()
        split.addLayout(left)
        search = QLineEdit()
        search.setPlaceholderText("Find a setting")
        search.setClearButtonEnabled(True)
        left.addWidget(search)
        self.nav = QListWidget()
        self.nav.setFixedWidth(158)
        self.nav.setSpacing(3)
        left.addWidget(self.nav)
        self.pages = QStackedWidget()
        split.addWidget(self.pages, 1)
        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.keywords = []

        def page(title, icon, words):
            item = QListWidgetItem(self.style().standardIcon(icon), title)
            self.nav.addItem(item)
            self.keywords.append((title + " " + words).lower())
            panel = QWidget()
            self.pages.addWidget(panel)
            box = QVBoxLayout(panel)
            box.setContentsMargins(10, 2, 0, 2)
            heading = QLabel("<h2>" + title + "</h2>")
            box.addWidget(heading)
            return box

        def choices(parent, label, index, options):
            group = QGroupBox(label)
            line = QHBoxLayout(group)
            buttons = QButtonGroup(group)
            for j, option in enumerate(options):
                b = QRadioButton(option)
                b.setChecked(values[index] == j)
                buttons.addButton(b, j)
                line.addWidget(b)
            buttons.idClicked.connect(lambda value: self.select(index, value))
            line.addStretch()
            parent.addWidget(group)

        def info(box, text):
            label = QLabel(text)
            label.setWordWrap(True)
            box.addWidget(label)

        def fields(box, entries):
            form = QFormLayout()
            form.setHorizontalSpacing(28)
            form.setVerticalSpacing(12)
            for title, value in entries:
                form.addRow(title, QLabel(str(value)))
            box.addLayout(form)
            box.addStretch()

        box = page("Appearance", QStyle.SP_DesktopIcon, "wallpaper background solid color theme")
        choices(box, "Wallpaper", 0, ["Twilight", "Aurora", "Solid", "Flow"])
        choices(box, "Solid background color", 1, ["Ocean", "Pine", "Plum"])
        choices(box, "Desktop controls", 2, ["Light", "Dark"])
        info(
            box,
            "Applications use the default Qt style. Desktop changes take effect when you click Apply.",
        )
        box.addStretch()
        box = page(
            "Display", QStyle.SP_ComputerIcon, "resolution screen calendar clock uptime panel"
        )
        modes, self.boot_mode, self.current_mode = (
            rpc("display", "list") if QApplication.platformName() == "xcb" else ([], [w, h], [w, h])
        )
        self.resolution = QComboBox()
        for width, height in modes or [self.current_mode]:
            aspect = (
                "4:3"
                if width * 3 == height * 4
                else "16:10" if width * 10 == height * 16 else "16:9"
            )
            if (width, height) == (1360, 768):
                aspect = "≈16:9"
            self.resolution.addItem(f"{width} × {height}    ({aspect})", [width, height])
        self.resolution.setCurrentIndex(self.resolution.findData(self.current_mode))
        self.resolution.setEnabled(bool(modes))
        row(box, QLabel("Screen resolution"), self.resolution).setStretch(1, 1)
        self.display_note = QLabel()
        self.display_note.setWordWrap(True)
        self.display_note.setText(
            "Click Apply to preview for 15 seconds."
            if modes
            else "This display uses the resolution selected at startup."
        )
        box.addWidget(self.display_note)
        self.confirmation = QWidget()
        actions = QHBoxLayout(self.confirmation)
        actions.setContentsMargins(0, 0, 0, 0)
        self.keep = self.action("Keep changes", self.keep_mode)
        actions.addWidget(self.keep)
        actions.addWidget(self.action("Revert", lambda: rpc("display", "revert")))
        self.confirmation.hide()
        box.addWidget(self.confirmation)
        self.preview = QTimer(self)
        self.preview.timeout.connect(lambda: self.attempt(self.poll_mode))
        choices(box, "Show uptime in calendar", 6, ["Hidden", "Visible"])
        fields(
            box,
            [
                ("Renderer", "Qt software rasterizer"),
                (
                    "Window system",
                    "X.Org :0 · Qt XCB" if QApplication.platformName() == "xcb" else "PyDesktop",
                ),
                ("Workspaces", "4   ·   Ctrl + Alt + Left / Right"),
            ],
        )
        box = page("Mouse", QStyle.SP_ArrowUp, "pointer cursor speed color")
        choices(box, "Pointer speed", 3, ["1×", "2×", "3×"])
        if QApplication.platformName() == "xcb":
            choices(box, "Desktop cursor", 4, ["X11 default", "Gold", "Classic X"])
            info(box, "Applications choose their own cursors for text, links and other controls.")
        else:
            choices(box, "Pointer color", 4, ["White", "Gold"])
        box.addStretch()
        box = page("Network", QStyle.SP_DriveNetIcon, "ipv4 ipv6 dns internet address device wifi wi-fi wireless")
        self.network = QLabel()
        self.network.setWordWrap(True)
        self.network.setTextFormat(Qt.PlainText)
        box.addWidget(self.network)
        box.addStretch()
        self.update_net()
        box.addWidget(self.action("Refresh", self.update_net))
        box = page("Storage", QStyle.SP_DriveHDIcon, "home files disk persistence")
        fields(
            box,
            [
                ("Home directory", "Persistent storage" if persistent else "Temporary session"),
                ("Python packages", os.path.expanduser("~/packages")),
                ("System image", "Read-only"),
            ],
        )
        info(box, "Use PyDisk to inspect devices and mounted filesystems.")
        box.addWidget(self.action("Open PyDisk", lambda: rpc("disk")))
        box = page(
            "System",
            QStyle.SP_FileDialogInfoView,
            "about device hostname cpu memory version computer",
        )
        self.hostname = QLineEdit(name)
        self.oldname = name
        row(box, QLabel("Device name"), self.hostname)
        fields(
            box,
            [
                ("Operating system", "PyOS " + version),
                ("Architecture", arch),
                ("Processor", f"{vendor}   ·   {cpus} CPUs"),
                ("Physical memory", size(memory[0])),
                ("Qt", qVersion()),
                ("PySide6", __version__),
                ("Build", build),
            ],
        )
        box = page("Battery", QStyle.SP_ComputerIcon, "power charge battery health AC charger")
        self.charge = QProgressBar()
        box.addWidget(self.charge)
        self.battery = QLabel()
        self.battery.setWordWrap(True)
        self.battery.setTextFormat(Qt.PlainText)
        box.addWidget(self.battery)
        box.addStretch()
        self.battery_timer = QTimer(self)
        self.battery_timer.timeout.connect(self.update_battery)
        self.battery_timer.start(3000)
        self.nav.currentRowChanged.connect(self.update_battery)
        self.nav.setCurrentRow(self.pages.count() - 1 if path == "battery" else 0)
        search.textChanged.connect(self.find)
        self.status.setText("Persistent settings" if persistent else "Temporary session")
        self.apply = self.action("Apply", self.commit, QStyle.SP_DialogApplyButton)
        self.apply.setEnabled(False)
        self.hostname.textChanged.connect(self.changed)
        self.resolution.currentIndexChanged.connect(self.changed)
        self.reset_button = self.action("Reset to defaults", self.reset)
        row(self.box, self.status, self.reset_button, self.apply).setStretch(0, 1)

    def find(self, query):
        visible = []
        for i, text in enumerate(self.keywords):
            hide = query.lower().strip() not in text
            self.nav.item(i).setHidden(hide)
            if not hide:
                visible.append(i)
        self.pages.setVisible(bool(visible))
        if visible:
            self.nav.setCurrentRow(visible[0])
        self.status.setText("" if visible else "No matching settings")

    def update_net(self):
        net = rpc("config")[5]
        with open("/proc/netinfo") as stream:
            link = stream.read().strip()
        with open("/proc/pyhardware") as stream:
            radios = json.load(stream).get("wifi", [])
        text = [link if net else "Offline"]
        if net:
            text.append("%d received    ·    %d sent" % tuple(net[1:]))
        text.append("\nWi-Fi")
        for radio in radios:
            text.append("{vendor}  {id}   ·   {subsystem}\n{state}".format(**radio))
        if not radios:
            text.append("No wireless PCI controller detected.")
        elif not any(r["driver"] for r in radios):
            text.append("No wireless driver is bound to this controller.")
        self.network.setText("\n".join(text))

    def update_battery(self, *_):
        if self.nav.currentRow() != self.pages.count() - 1:
            return
        with open("/proc/battery") as stream:
            b = json.load(stream)
        self.charge.setVisible("capacity" in b)
        self.charge.setValue(b.get("capacity", 0))
        text = [b["status"] if b.get("present") else "No battery detected"]
        if "error" in b:
            text.append(b["error"])
        if "online" in b:
            text.append("Charger connected" if b["online"] else "On battery")
        if b.get("critical"):
            text.append("Battery critically low. Save your work.")
        if "charge_full" in b:
            text.append("\n%d of %d mAh" % (b["charge_now"] // 1000, b["charge_full"] // 1000))
            if "charge_full_design" in b:
                text.append("Full capacity is %.0f%% of design" %
                            (100 * b["charge_full"] / b["charge_full_design"]))
        if "cycle_count" in b:
            text.append("Charge cycles    %d" % b["cycle_count"])
        if "voltage_now" in b:
            text.append("Voltage    %.2f V" % (b["voltage_now"] / 1000000))
        self.battery.setText("\n".join(text))

    def select(self, i, j):
        self.values[i] = j
        self.changed()

    def changed(self):
        self.apply.setEnabled(
            not self.preview.isActive()
            and (
                self.saved != self.values
                or self.oldname != self.hostname.text()
                or self.resolution.currentData() != self.current_mode
            )
        )

    def poll_mode(self):
        current, seconds, message = rpc("display", "status")
        if seconds == 0:
            self.preview.stop()
            self.current_mode = current
            self.resolution.setCurrentIndex(self.resolution.findData(current))
            self.resolution.setEnabled(True)
            self.confirmation.hide()
            self.reset_button.setEnabled(True)
            self.display_note.setText("Click Apply to preview for 15 seconds.")
            self.status.setText(message)
            self.changed()
        elif seconds > 0:
            self.keep.setEnabled(True)
            self.display_note.setText(
                f"Keep {current[0]} × {current[1]}? Reverting in {seconds} seconds."
            )
        else:
            self.keep.setEnabled(False)
            self.display_note.setText("Switching resolution…")

    def keep_mode(self):
        rpc("display", "keep")
        self.poll_mode()

    def reset(self):
        if self.preview.isActive():
            rpc("display", "revert")
            return
        self.resolution.setCurrentIndex(self.resolution.findData(self.boot_mode))
        self.values = [3, 0, 0, 0, 0, 0, 1]
        for group, i in zip(self.pages.findChildren(QButtonGroup), (0, 1, 2, 6, 3, 4)):
            group.button(self.values[i]).setChecked(True)
        self.changed()

    def commit(self):
        if self.hostname.text() != self.oldname:
            rpc("hostname", self.hostname.text())
            self.oldname = self.hostname.text()
        if self.saved != self.values:
            rpc("settings", self.values)
            self.saved = self.values.copy()
        self.status.setText("Changes applied")
        if self.resolution.currentData() != self.current_mode:
            rpc("display", "preview", *self.resolution.currentData())
            self.pages.setVisible(True)
            self.nav.item(1).setHidden(False)
            self.nav.setCurrentRow(1)
            self.resolution.setEnabled(False)
            self.keep.setEnabled(False)
            self.confirmation.show()
            self.reset_button.setEnabled(False)
            self.status.setText("Display preview")
            self.preview.start(350)
            self.poll_mode()
        self.changed()


class Terminal(App):
    def __init__(self, path):
        super().__init__("PyTerminal")
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumBlockCount(1200)
        self.box.addWidget(self.output)
        self.prompt = QLabel()
        self.line = QLineEdit()
        self.history = []
        row(self.box, self.prompt, self.line, self.action("Run", self.run)).setStretch(1, 1)
        self.line.returnPressed.connect(self.run)
        self.line.setFocus()
        self.shortcut("Ctrl+D", lambda: self.control("eof"))
        self.shortcut("Ctrl+C", lambda: self.control("cancel"))
        self.shortcut("Ctrl+L", lambda: self.control("clear"))
        self.shortcut("Up", lambda: self.recall(-1))
        self.shortcut("Down", lambda: self.recall(1))
        self.foot()
        self.control("snapshot")
        self.repeat(85, lambda: self.show_state(rpc("snapshot")))

    def recall(self, delta):
        if self.history:
            self.index = max(0, min(len(self.history), self.index + delta))
            self.line.setText((self.history + [""])[self.index])

    def run(self):
        command = self.line.text()
        if command:
            self.history.append(command)
        self.index = len(self.history)
        self.control("run", command)

    def control(self, op, source=""):
        self.line.clear()
        self.show_state(rpc("terminal", op, source))

    def show_state(self, state):
        if not state:
            return
        text, prompt, job = state
        self.output.setPlainText(text.rstrip("\n"))
        self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())
        self.prompt.setText(prompt)
        self.line.setEnabled(job is None)
        if job is None:
            self.line.setFocus()


def check_text(path, meta):
    if path.startswith("/dev/") or meta.get("special"):
        raise ValueError("Device or special file. Select a regular text file.")
    if meta["size"] > 1048576:
        raise ValueError("PyEdit opens text files up to 1 MiB")
    if meta.get("program") and path.startswith(("/bin/", "/usr/bin/")):
        raise ValueError("Executable program. Run it in PyTerminal.")


class Editor(App):
    def __init__(self, path):
        super().__init__("PyEdit")
        self.path = QLineEdit(path or os.path.expanduser("~/untitled.txt"))
        self.text = QPlainTextEdit()
        self.text.document().modificationChanged.connect(self.modified)
        self.text.cursorPositionChanged.connect(self.position)
        row(
            self.box,
            self.path,
            self.action("Open", self.load, QStyle.SP_DialogOpenButton),
            self.action("Save", self.save, QStyle.SP_DialogSaveButton),
        )
        row(
            self.box,
            self.action("New", self.new),
            self.action("Undo", self.text.undo),
            self.action("Redo", self.text.redo),
            self.action("Cut", self.text.cut),
            self.action("Copy", self.text.copy),
            self.action("Paste", self.text.paste),
            None,
        )
        self.box.addWidget(self.text)
        self.shortcut("Ctrl+S", self.save)
        self.shortcut("Ctrl+O", self.path.setFocus)
        self.shortcut("Ctrl+N", self.new)
        self.foot()
        if path:
            self.attempt(self.load)
        self.text.setFocus()

    def position(self):
        c = self.text.textCursor()
        self.status.setText(
            (
                "Read only    •    Save to a new path for a copy    |    "
                if self.text.isReadOnly()
                else ""
            )
            + f"Line {c.blockNumber() + 1}    Column {c.positionInBlock() + 1}"
        )

    def modified(self, value):
        rpc("modified", value)
        self.setWindowTitle(
            ("* " if value else "") + os.path.basename(self.path.text()) + " - PyEdit"
        )

    def new(self):
        if self.text.document().isModified():
            raise ValueError("Save changes before starting a new file")
        rpc("track", None)
        self.path.setText(os.path.expanduser("~/untitled.txt"))
        self.text.setReadOnly(False)
        self.text.clear()
        self.text.setFocus()

    def load(self):
        if self.text.document().isModified():
            raise ValueError("Save changes before opening another file")
        meta = rpc("meta", self.path.text())
        check_text(self.path.text(), meta)
        data = rpc("readtext", self.path.text())
        if "\0" in data:
            raise ValueError("Binary file")
        self.text.setReadOnly(meta["readonly"])
        rpc("track", self.path.text())
        self.text.setPlainText(data)
        self.modified(False)
        self.position()

    def save(self):
        rpc("writetext", self.path.text(), self.text.toPlainText())
        rpc("track", self.path.text())
        self.text.setReadOnly(False)
        self.text.document().setModified(False)
        self.modified(False)
        self.status.setText("Saved " + self.path.text())


def main(name, path):
    app = QApplication([])
    window = apps[name](path)
    window.show()
    raise SystemExit(app.exec())


class Files(App):
    places = (
        ("System", "/", QStyle.SP_ComputerIcon),
        ("Home", os.path.expanduser("~"), QStyle.SP_DirHomeIcon),
        ("Config", "/etc", QStyle.SP_FileDialogDetailedView),
        ("Programs", "/usr/bin", QStyle.SP_FileDialogListView),
        ("Libraries", "/lib", QStyle.SP_DirIcon),
        ("PyOS source", "/usr/src/pyos", QStyle.SP_DirIcon),
        ("Processes", "/proc", QStyle.SP_DirIcon),
        ("Hardware", "/sys", QStyle.SP_ComputerIcon),
        ("Devices", "/dev", QStyle.SP_DriveHDIcon),
        ("Temporary", "/tmp", QStyle.SP_DirIcon),
    )

    def __init__(self, path):
        super().__init__("PyFiles")
        self.history = []
        self.index = -1
        self.cwd = "/"
        self.path = QLineEdit()
        self.path.returnPressed.connect(lambda: self.attempt(self.location))
        self.table = grid(["Name", "Type", "Size", "Permissions"])
        self.table.header().setStretchLastSection(False)
        self.table.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.header().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.itemActivated.connect(lambda *_: self.attempt(self.open))
        self.table.itemSelectionChanged.connect(self.select)
        self.back = self.action("", lambda: self.travel(-1), QStyle.SP_ArrowBack)
        self.next = self.action("", lambda: self.travel(1), QStyle.SP_ArrowForward)
        self.up = self.action("", self.parent_folder, QStyle.SP_ArrowUp)
        reload = self.action("", self.refresh, QStyle.SP_BrowserReload)
        for b, label in zip(
            (self.back, self.next, self.up, reload),
            ("Back (Ctrl+[)", "Forward (Ctrl+])", "Up (Ctrl+Up)", "Refresh (F5)"),
        ):
            b.setToolTip(label)
            b.setFixedWidth(32)
        self.hidden = self.action("Hidden", self.refresh)
        self.hidden.setCheckable(True)
        self.hidden.setToolTip("Show hidden files (Ctrl+H)")
        row(self.box, self.back, self.next, self.up, self.path, reload, self.hidden).setStretch(
            3, 1
        )
        self.sidebar = QListWidget()
        self.sidebar.setFixedWidth(142)
        self.sidebar.setSpacing(3)
        for label, folder, icon in self.places:
            item = QListWidgetItem(self.style().standardIcon(icon), label)
            item.setToolTip(folder)
            self.sidebar.addItem(item)
        self.sidebar.itemClicked.connect(lambda item: self.place(self.sidebar.row(item)))
        self.sidebar.itemActivated.connect(lambda item: self.place(self.sidebar.row(item)))
        row(self.box, self.sidebar, self.table).setStretch(1, 1)
        self.name = QLineEdit()
        self.name.setPlaceholderText("New name or destination path")
        self.create = self.action("New folder", lambda: self.change("mkdir"))
        self.rename = self.action("Rename", lambda: self.change("move"))
        self.copy = self.action("Copy", lambda: self.change("copyfile"))
        self.delete = self.action("Delete", lambda: self.change("remove"))
        row(self.box, self.name, self.create, self.rename, self.copy, self.delete)
        row(
            self.box,
            self.action("Disks", lambda: rpc("launch", "pydisk")),
            self.status,
            self.action("Open", self.open, QStyle.SP_DialogOpenButton),
        ).setStretch(1, 1)
        self.shortcut("Ctrl+L", self.address)
        self.shortcut("Ctrl+H", self.hidden.click)
        self.shortcut("F5", self.refresh)
        self.shortcut("Ctrl+[", self.back.click)
        self.shortcut("Ctrl+]", self.next.click)
        self.shortcut("Ctrl+Up", self.up.click)
        self.shortcut("Alt+Home", lambda: self.go(os.path.expanduser("~")))
        self.go("/")
        if path and path != "/":
            self.attempt(lambda: self.go(path))

    def address(self):
        self.path.setFocus()
        self.path.selectAll()

    def parent_folder(self):
        self.go(os.path.dirname(self.cwd))

    def place(self, i):
        if i >= 0 and self.places[i][1] != self.cwd:
            self.attempt(lambda: self.go(self.places[i][1]))

    def location(self):
        path = rpc("normalize", self.path.text(), self.cwd)
        self.path.setText(self.cwd)
        self.visit(path)

    def travel(self, delta):
        self.go(self.history[self.index + delta], self.index + delta)

    def refresh(self):
        self.go(self.cwd, self.index)

    def select(self):
        item = self.table.currentItem()
        self.name.setText(item.text(0) if item else "")
        self.name.setEnabled(self.writable or bool(item and item.text(1) in ("File", "Program")))
        self.delete.setText("Delete")
        self.copy.setEnabled(bool(item and item.text(1) in ("File", "Program")))
        for b in (self.rename, self.delete):
            b.setEnabled(bool(item and self.writable))
        self.status.setText(item.toolTip(0) if item else self.summary)

    def selected(self):
        item = self.table.currentItem()
        if not item:
            raise ValueError("Choose an item first")
        return os.path.join(self.cwd, item.text(0))

    def open(self):
        self.visit(self.selected())

    def visit(self, path):
        meta = rpc("meta", path)
        if meta["directory"]:
            self.go(path)
        else:
            check_text(path, meta)
            rpc("launch", "pyedit", path)

    def change(self, op):
        name = self.name.text()
        if not name:
            raise ValueError("Enter a name")
        dest = os.path.join(self.cwd, name)
        if op == "remove":
            if self.delete.text() == "Delete":
                self.status.setText("Delete " + self.selected() + "?")
                self.delete.setText("Confirm")
                return
            rpc(op, self.selected(), rpc("meta", self.selected(), "lstat")["directory"])
        elif op == "mkdir":
            rpc(op, dest)
        else:
            if rpc("exists", dest):
                raise ValueError("Destination already exists")
            rpc(op, self.selected(), dest)
        self.refresh()

    def highlight(self, folder):
        matches = [
            i
            for i, (_, path, _) in enumerate(self.places)
            if folder == path or folder.startswith(path.rstrip("/") + "/")
        ]
        self.sidebar.blockSignals(True)
        self.sidebar.setCurrentRow(matches[-1])
        self.sidebar.blockSignals(False)

    def go(self, folder, index=None):
        folder = rpc("normalize", folder, self.cwd)
        try:
            names, dirs = rpc("entries", folder)
            writable = not rpc("meta", folder)["readonly"]
            volume = rpc("volume", folder).split("   /   ")[0]
        except Exception:
            self.highlight(self.cwd)
            raise
        self.highlight(folder)
        if index is not None:
            self.index = index
        elif not self.history or folder != self.cwd:
            self.history[self.index + 1 :] = [folder]
            self.index += 1
        self.back.setEnabled(self.index > 0)
        self.next.setEnabled(self.index + 1 < len(self.history))
        self.up.setEnabled(folder != "/")
        self.cwd = folder
        self.writable = writable
        self.create.setEnabled(writable)
        self.path.setText(folder)
        dirs = set(dirs)
        visible = [name for name in names if self.hidden.isChecked() or not name.startswith(".")]
        self.summary = f"{len(visible)} items    •    {volume}" + (
            "" if writable else "    •    Read only"
        )
        icons = [
            self.style().standardIcon(i)
            for i in (QStyle.SP_FileIcon, QStyle.SP_DirIcon, QStyle.SP_FileLinkIcon)
        ]
        rows = []
        for name in sorted(visible, key=lambda n: (n not in dirs, n.casefold())):
            path = os.path.join(folder, name)
            kind = "Folder" if name in dirs else "File"
            nbytes = perms = ""
            detail = "Metadata unavailable"
            icon = int(name in dirs)
            try:
                m = rpc("meta", path, "lstat")
                mode = m["mode"]
                if not stat.S_IFMT(mode):
                    mode |= stat.S_IFDIR if m["directory"] else stat.S_IFREG
                perms = stat.filemode(mode)
                if m.get("link"):
                    icon, kind = 2, "Link"
                elif m.get("special"):
                    kind = "Device"
                elif not m["directory"]:
                    if m.get("program"):
                        kind = "Program"
                    n = m["size"]
                    nbytes = (
                        f"{n} B" if n < 1024 else f"{n/1024:.1f} KiB" if n < 1048576 else size(n)
                    )
                owner, group = m["uid"], m["gid"]
                detail = f"UID {owner}    GID {group}    •    {mode & 0o7777:04o}"
                if m["readonly"]:
                    detail += "    •    Read only"
            except (RuntimeError, OSError):
                pass
            item = QTreeWidgetItem([name, kind, nbytes, perms])
            item.setToolTip(0, detail)
            item.setIcon(0, icons[icon])
            rows.append(item)
        self.table.clear()
        self.table.addTopLevelItems(rows)
        self.select()
        self.table.setFocus()


class Calculator(App):
    def __init__(self, path):
        super().__init__("Calculator")
        self.expression = QLineEdit()
        self.expression.setMaxLength(48)
        self.expression.setAlignment(Qt.AlignRight)
        self.expression.returnPressed.connect(self.compute)
        self.box.addWidget(self.expression)
        pad = QGridLayout()
        self.box.addLayout(pad)
        for i, label in enumerate("C ← . / 7 8 9 * 4 5 6 - 1 2 3 + 0 =".split()):
            fn = {
                "C": self.expression.clear,
                "←": self.expression.backspace,
                "=": self.compute,
            }.get(label, lambda v=label: self.expression.insert(v))
            b = button(label, fn)
            b.setFocusPolicy(Qt.NoFocus)
            b.setMinimumHeight(42)
            pad.addWidget(b, i // 4, i % 4, 1, 3 if label == "=" else 1)
        self.foot()
        self.expression.setFocus()

    def compute(self):
        from arithmetic import calculate

        try:
            text = self.expression.text()
            result = calculate(text)
            self.status.setText(text + " = " + result)
            self.expression.setText(result)
            self.expression.selectAll()
        except ValueError as e:
            self.status.setText(str(e))


class Monitor(App):
    def __init__(self, path):
        super().__init__("PyTop")
        self.summary = QLabel()
        self.box.addWidget(self.summary)
        self.usage = QProgressBar()
        self.box.addWidget(self.usage)
        self.table = grid(["PID", "Process", "State", "Slices", "Preemptions", "CPU mask"])
        self.box.addWidget(self.table)
        row(
            self.box,
            self.status,
            None,
            self.action("Refresh", self.refresh),
            self.action("End task", self.end),
        )
        self.refresh()
        self.repeat(1200, self.refresh)

    def end(self):
        item = self.table.currentItem()
        if not item:
            raise ValueError("Choose a process")
        rpc("manage", int(item.text(0)), item.text(2) in ("faulted", "killed", "exited"))
        self.refresh()

    def refresh(self):
        stats, capacity, ticks, cpus, activity, hardware, storage, rows = rpc("monitor")
        total, free = stats[:2]
        self.summary.setText(
            f"{cpus} CPUs     •     {size(free)} free of {size(total)}     •     {activity[0]} windows"
        )
        self.usage.setValue(round(100 * (total - free) / total))
        self.usage.setFormat("Memory in use   %p%")
        self.status.setText(
            f"{hardware[0]} PCI devices     {hardware[3]} mounts     {storage[2]} reads     {storage[3]} writes"
        )
        selected = self.table.currentItem()
        pid = selected.text(0) if selected else ""
        self.table.clear()
        for entry in rows:
            item = QTreeWidgetItem([str(n) for n in entry[:5]] + [hex(entry[6])])
            self.table.addTopLevelItem(item)
            if item.text(0) == pid:
                self.table.setCurrentItem(item)


class Disk(App):
    def __init__(self, path):
        super().__init__("PyDisk")
        self.table = grid(["Device", "Type", "Capacity", "Filesystem", "Mount", "Access"])
        self.table.itemSelectionChanged.connect(self.select)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.box.addWidget(self.table)
        self.box.addWidget(self.info)
        self.toggle = self.action("Mount", self.change)
        row(self.box, self.action("Refresh", self.refresh), None, self.toggle)
        self.foot()
        self.refresh()

    def select(self):
        item = self.table.currentItem()
        self.toggle.setEnabled(False)
        if not item:
            return
        r = self.data[item.text(0)]
        self.toggle.setText("Unmount" if r["mount"] else "Mount read-only")
        self.toggle.setEnabled(bool(r["fstype"] or r["mount"]))
        self.info.setText(
            f"{r['driver']}   ·   {r['sector']} bytes per sector   ·   {r['count']} sectors   ·   {r['errors']} errors\n"
            + (r["error"] or r["uid"] or r["label"] or "")
        )

    def change(self):
        rpc("toggle", self.table.currentItem().text(0))
        self.refresh()

    def refresh(self):
        hardware, rows = rpc("inventory")
        self.status.setText(hardware)
        self.table.clear()
        self.data = {r["name"]: r for r in rows}
        for r in rows:
            self.table.addTopLevelItem(
                QTreeWidgetItem(
                    [
                        r["name"],
                        r["kind"] or r["table"] or "Disk",
                        size(r["capacity"]),
                        r["fstype"] or "—",
                        r["mount"] or "—",
                        "Read only" if r["readonly"] else "Writable",
                    ]
                )
            )
        self.table.setCurrentItem(self.table.topLevelItem(0))
        self.select()


class About(App):
    def __init__(self, path):
        super().__init__("About PyOS")
        values, w, h, cpus, version, nic, memory, uptime, name = rpc("config")
        vendor, arch, persistent, build, _ = rpc("system")
        self.box.addWidget(QLabel("<h1>PyOS " + version + "</h1>"))
        form = QFormLayout()
        form.setVerticalSpacing(10)
        for label, value in [
            ("Device", name),
            ("Kernel", f"PyKernel   ·   {arch}   ·   {build}"),
            ("Processor", f"{vendor}   ·   {cpus} CPUs"),
            ("Memory", size(memory[0])),
            ("Display", f"{w} × {h}   ·   PyDesktop"),
            ("Applications", f"Qt {qVersion()}   ·   PySide6 {__version__}"),
            ("Runtime", os.sys.version.split()[0] + "   ·   CPython"),
            ("Home directory", "Persistent" if persistent else "Temporary"),
            ("Session", f"{uptime // 1000} seconds"),
        ]:
            form.addRow(label, QLabel(value))
        self.box.addLayout(form)
        self.box.addStretch()
        row(self.box, None, button("Close", self.close))


apps = {
    "pysettings": Settings,
    "pyterminal": Terminal,
    "pyedit": Editor,
    "pyfiles": Files,
    "pytop": Monitor,
    "pydisk": Disk,
    "pycalculator": Calculator,
    "about": About,
}
