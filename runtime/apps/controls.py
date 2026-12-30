"""System tools. Windows use the active desktop account."""

import os, sys, json, zipfile, tarfile
from PySide6.QtWidgets import (
    QLabel,
    QTreeWidgetItem,
    QPlainTextEdit,
    QLineEdit,
    QComboBox,
    QScrollArea,
    QMessageBox,
    QFileDialog,
    QCheckBox,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QTransform
from suite import App, row, grid, rpc, Disk, Monitor
from manage import request
from unitfiles import read
import pypkg


def call(*args):
    code, result = request(list(args))
    if code:
        raise ValueError(result)
    return result


class Services(App):
    def __init__(self, path):
        super().__init__("PyServices")
        self.table = grid(["Unit", "State", "Main PID", "Startup"])
        self.box.addWidget(self.table)
        self.detail = QPlainTextEdit(readOnly=True)
        self.detail.setMaximumHeight(120)
        self.box.addWidget(self.detail)
        self.table.itemSelectionChanged.connect(lambda: self.attempt(self.inspect))
        row(
            self.box,
            self.action("Refresh", self.refresh),
            *[
                self.action(k.title(), lambda k=k: self.control(k))
                for k in ("start", "stop", "restart", "enable", "disable", "mask", "unmask")
            ],
        )
        self.foot()
        self.refresh()

    def unit(self):
        return self.table.currentItem().text(0)

    def inspect(self):
        if not self.table.currentItem():
            return
        n = self.unit()
        info = json.loads(call("pyctl", "show", n))
        recent = call("pyjournal", "-u", n).splitlines()[-2:]
        self.detail.setPlainText(
            "Dependencies   "
            + "   ".join(call("pyctl", "list-dependencies", n).splitlines()[:-1])
            + f"\nRestarts   {info['restarts']}     Exit   {info.get('exit','—')}     Started   {info.get('started','—')} s\n"
            + "\n".join(recent)
        )

    def refresh(self):
        name = self.unit() if self.table.currentItem() else "network.service"
        flags = dict(line.split() for line in call("pyctl", "list-unit-files").splitlines())
        self.table.clear()
        for line in call("pyctl", "list-units").splitlines()[1:]:
            k, state, pid = line.split()
            item = QTreeWidgetItem([k, state, pid[4:].replace("None", "—"), flags[k]])
            self.table.addTopLevelItem(item)
            if k == name:
                self.table.setCurrentItem(item)

    def control(self, cmd):
        self.status.setText(call("pyctl", cmd, self.unit()))
        self.refresh()


class Logs(App):
    def __init__(self, path):
        super().__init__("PyLogs")
        self.boot = QComboBox()
        self.boot.addItems(["Current boot", "Previous boot", "All boots"])
        self.unit = QLineEdit(placeholderText="Unit or kernel")
        self.search = QLineEdit(placeholderText="Filter messages")
        self.follow = QCheckBox("Follow")
        row(self.box, self.boot, self.unit, self.search, self.follow)
        self.out = QPlainTextEdit(readOnly=True)
        self.box.addWidget(self.out)
        row(
            self.box,
            self.action("Refresh", self.refresh),
            self.action("Export", self.export),
            None,
            self.status,
        )
        self.search.returnPressed.connect(lambda: self.attempt(self.refresh))
        self.unit.returnPressed.connect(lambda: self.attempt(self.refresh))
        self.repeat(3000, lambda: self.refresh() if self.follow.isChecked() else None)
        self.refresh()

    def refresh(self):
        args = [["-b"], ["-b", "-1"], []][self.boot.currentIndex()].copy()
        if self.unit.text():
            args += ["-u", self.unit.text()]
        lines = [
            l
            for l in call("pyjournal", *args).splitlines()
            if self.search.text().lower() in l.lower()
        ]
        self.out.setPlainText("\n".join(lines))
        self.out.verticalScrollBar().setValue(self.out.verticalScrollBar().maximum())
        self.status.setText(str(len(lines)) + " matching lines · milliseconds since boot")

    def export(self):
        path = QFileDialog.getSaveFileName(self, "Export messages", os.path.expanduser("~/journal.txt"))[0]
        if path:
            with open(path, "x") as f:
                f.write(self.out.toPlainText())


class Packages(App):
    def __init__(self, path):
        super().__init__("PyPackages")
        self.search = QLineEdit(placeholderText="Search the signed local repository")
        self.search.textChanged.connect(lambda: self.attempt(self.refresh))
        self.box.addWidget(self.search)
        self.table = grid(["Package", "Version", "Installed", "Description"])
        self.box.addWidget(self.table)
        row(
            self.box,
            *[
                self.action(k.title(), lambda k=k: self.execute(k))
                for k in ("update", "install", "remove", "verify", "depends", "history")
            ],
        )
        self.foot()
        self.refresh()

    def refresh(self):
        selected = self.table.currentItem()
        name = selected.text(0) if selected else "pynano"
        self.table.clear()
        db = pypkg.database()["packages"]
        for key, data in pypkg.index().items():
            if self.search.text().lower() not in (key + data["description"]).lower():
                continue
            item = QTreeWidgetItem(
                [key, data["version"], "Yes" if key in db else "No", data["description"]]
            )
            self.table.addTopLevelItem(item)
            if name == key:
                self.table.setCurrentItem(item)
        self.status.setText("Local PyOS repository   ·   Signature verified")

    def execute(self, key):
        args = [] if key in ("update", "history") else [self.table.currentItem().text(0)]
        result = (
            call("pypkg", key, *args)
            if key in ("install", "remove", "update")
            else pypkg.perform([key, *args])
        )
        self.refresh()
        self.status.setText(result[-350:] or "No dependencies")


class Network(App):
    def __init__(self, path):
        super().__init__("PyNetwork")
        self.fields = QPlainTextEdit(readOnly=True)
        self.box.addWidget(self.fields)
        self.host = QLineEdit("localhost")
        row(
            self.box,
            self.host,
            self.action("Resolve host", self.resolve),
            self.action("Refresh", self.refresh),
        )
        self.foot()
        self.refresh()

    def resolve(self):
        import socket

        self.status.setText(
            "   ".join(sorted(set(r[4][0] for r in socket.getaddrinfo(self.host.text(), None))))
        )

    def refresh(self):
        self.fields.setPlainText(
            "Interface\n"
            + read("/proc/netinfo")
            + "\n\nResolver configuration\n"
            + read("/etc/resolv.conf")
            + "\n\nService messages\n"
            + call("pyjournal", "-u", "network.service")
        )
        self.status.setText("See Settings > Network for adapter and Wi-Fi details.")


class Users(App):
    def __init__(self, path):
        super().__init__("PyUsers")
        self.table = grid(["Account", "UID", "GID", "Home", "Shell"])
        self.box.addWidget(self.table)
        self.groups = QLabel()
        self.box.addWidget(self.groups)
        self.name = QLineEdit(placeholderText="New account or group")
        row(
            self.box,
            self.name,
            self.action("Create account", lambda: self.add("useradd")),
            self.action("Create group", lambda: self.add("groupadd")),
        )
        self.password = QLineEdit(placeholderText="New desktop password for user")
        self.password.setEchoMode(QLineEdit.Password)
        row(self.box, self.password, self.action("Set sign-in password", self.enroll))
        self.foot()
        self.refresh()

    def enroll(self):
        secret = self.password.text()
        self.password.clear()
        self.status.setText(call("enroll", secret))

    def refresh(self):
        self.table.clear()
        for line in read("/etc/passwd").splitlines():
            name, _, uid, gid, _, home, shell = line.split(":")
            self.table.addTopLevelItem(QTreeWidgetItem([name, uid, gid, home, shell]))
        self.groups.setText(
            "Groups   " + "   ".join(l.split(":")[0] for l in read("/etc/group").splitlines())
        )

    def add(self, op):
        rpc(op, self.name.text())
        self.refresh()


class Image(App):
    def __init__(self, path):
        super().__init__("PyImage")
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.view = QScrollArea()
        self.view.setWidget(self.image)
        self.view.setAlignment(Qt.AlignCenter)
        self.box.addWidget(self.view)
        row(
            self.box,
            self.action("Open", self.choose),
            self.action("Fit", self.fit),
            self.action("−", lambda: self.zoom(0.8)),
            self.action("+", lambda: self.zoom(1.25)),
            self.action("Rotate", self.rotate),
            self.action("Fullscreen", self.toggle),
        )
        self.foot()
        self.load(path or "/usr/share/pyos/desktop.png")
        QTimer.singleShot(100, self.fit)

    def choose(self):
        path = QFileDialog.getOpenFileName(self, "Open image", os.path.expanduser("~"))[0]
        if path:
            self.load(path)

    def load(self, path):
        pix = QPixmap(path)
        if pix.isNull():
            raise ValueError("Cannot decode image")
        self.pix = pix
        self.status.setText(f"{path}    {pix.width()} × {pix.height()}")
        self.fit()

    def fit(self):
        self.scale = (
            min(self.view.width() / self.pix.width(), self.view.height() / self.pix.height()) * 0.95
        )
        self.zoom(1)

    def zoom(self, factor):
        self.scale = max(
            0.01, min(self.scale * factor, 4096 / max(self.pix.width(), self.pix.height()))
        )
        self.image.setPixmap(
            self.pix.scaledToWidth(
                max(1, int(self.pix.width() * self.scale)), Qt.SmoothTransformation
            )
        )
        self.image.adjustSize()

    def rotate(self):
        self.pix = self.pix.transformed(QTransform().rotate(90))
        self.fit()

    def toggle(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()


class Archive(App):
    def __init__(self, path):
        super().__init__("PyArchive")
        self.path = QLineEdit(path or os.path.expanduser("~/documents.zip"))
        self.source = QLineEdit("/etc/os-release")
        self.dest = QLineEdit(os.path.expanduser("~/extracted"))
        row(self.box, QLabel("Archive"), self.path, self.action("Browse", self.refresh))
        self.table = grid(["File", "Bytes"])
        self.box.addWidget(self.table)
        row(self.box, QLabel("Source file"), self.source, self.action("Create", self.create))
        row(self.box, QLabel("New folder"), self.dest, self.action("Extract", self.extract))
        self.foot()
        self.status.setText("Create or open ZIP, TAR, tar.gz, tar.bz2 or tar.xz files.")
        if path:
            self.attempt(self.refresh)

    def create(self):
        from archives import create

        create(self.path.text(), self.source.text())
        self.refresh()

    def refresh(self):
        from archives import members

        self.table.clear()
        for name, size in members(self.path.text()):
            self.table.addTopLevelItem(QTreeWidgetItem([name, str(size)]))
        self.status.setText("Opened " + self.path.text())

    def extract(self):
        from archives import members

        list(members(self.path.text(), self.dest.text()))
        self.status.setText("Extracted to " + self.dest.text())


class Installer(App):
    def __init__(self, path):
        super().__init__("PyOS Installer")
        self.box.addWidget(QLabel("Install PyOS 26.0 on a blank VirtIO disk"))
        self.target = QComboBox()
        for item in rpc("inventory")[1]:
            if (
                item["driver"] == "virtio-blk"
                and not item["readonly"]
                and not item["mount"]
                and not item["table"]
                and not item["fstype"]
                and item["capacity"] >= 640 << 20
            ):
                self.target.addItem("/dev/" + item["name"])
        if path:
            self.target.setCurrentText(path)
        self.box.addWidget(self.target)
        self.box.addWidget(
            QLabel(
                "English  ·  US keyboard  ·  UTC  ·  user (UID 1000)\nUEFI partition 64 MiB  ·  ext2 root and home on remaining space\nAll sectors must be blank. The selected disk will be partitioned."
            )
        )
        self.confirm = QLineEdit(placeholderText="Type the full device path to confirm")
        self.box.addWidget(self.confirm)
        self.install = self.action("Install PyOS", self.begin)
        self.box.addWidget(self.install)
        self.output = QPlainTextEdit(readOnly=True)
        self.box.addWidget(self.output)
        self.foot()
        self.status.setText(
            "Authorize from the console with pyadmin pyinstaller /dev/vdX"
            if not path
            else "Ready for confirmation"
        )

    def begin(self):
        target = self.target.currentText()
        if not target or self.confirm.text() != target:
            raise ValueError("Verify the selected device path")
        self.install.setEnabled(False)
        self.target.setEnabled(False)
        self.step()

    def step(self):
        try:
            result = rpc("install", self.target.currentText())
            if result is None:
                self.status.setText("Shut down and remove the live ISO.")
                return
            self.output.appendPlainText(result)
            QTimer.singleShot(30, self.step)
        except Exception as e:
            self.status.setText(str(e))


class Disks(Disk):
    def __init__(self, path):
        super().__init__(path)
        self.setWindowTitle("PyDisks")
        if os.geteuid():
            self.toggle.hide()


class SystemMonitor(Monitor):
    def __init__(self, path):
        super().__init__(path)
        self.setWindowTitle("PyMonitor")
        self.table.setSortingEnabled(True)


apps = dict(
    pyservices=Services,
    pylogs=Logs,
    pypackages=Packages,
    pyarchive=Archive,
    pydisks=Disks,
    pynetwork=Network,
    pymonitor=SystemMonitor,
    pyusers=Users,
    pyimage=Image,
    pyinstaller=Installer,
)


class Greeter(App):
    def __init__(self, path):
        super().__init__("Sign in to PyOS")
        self.box.addWidget(QLabel("PyOS 26.0     /     user"))
        self.password = QLineEdit(placeholderText="Password")
        self.password.setEchoMode(QLineEdit.Password)
        self.box.addWidget(self.password)
        self.password.returnPressed.connect(lambda: self.attempt(self.login))
        self.box.addWidget(self.action("Sign in", self.login))
        self.foot()

    def login(self):
        secret = self.password.text()
        self.password.clear()
        call("login", secret)
        self.close()


apps["pygreeter"] = Greeter
