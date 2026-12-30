"""PyOS desktop clients running as ordinary top-level Qt/XCB windows."""

import os
import stat
import sys

name, path, width, height = sys.argv[1:]
web_channel = None
if name == "pybrowser" and os.geteuid() == 0:
    # Fork before importing Qt. Chromium must start without root privileges.
    import socket

    ui, engine = socket.socketpair()
    engine_pid = os.fork()
    if engine_pid:
        engine.close()
        web_channel = ui
    else:
        ui.close()
        web_channel = engine
        os.setgroups([1000])
        os.setgid(1000)
        os.setuid(1000)
        os.environ.update(USER="user", LOGNAME="user", HOME="/home/user")
        os.chdir("/home/user")

if name == "pyterminal":
    # Fork before starting Qt or creating its X connection.
    root_shell = os.geteuid() == 0
    master, slave = os.openpty()
    child = os.fork()
    if not child:
        os.close(master)
        os.login_tty(slave)
        os.execv("/bin/sh", ["sh", "-i"])
    os.close(slave)
    os.set_blocking(master, False)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QTextCursor, QFontMetrics
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QMessageBox
import suite


class Terminal(QPlainTextEdit):
    def __init__(self, path):
        import codecs

        super().__init__()
        self.setWindowTitle("PyTerminal (root)" if root_shell else "PyTerminal")
        self.setReadOnly(True)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
        self.setMaximumBlockCount(4000)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.pump)
        self.timer.start(35)
        self.decoder = codecs.getincrementaldecoder("utf8")("replace")
        self.pending = bytearray()

    def resizeEvent(self, event):
        import termios

        super().resizeEvent(event)
        metrics = QFontMetrics(self.font())
        termios.tcsetwinsize(
            master,
            (
                max(1, self.viewport().height() // metrics.lineSpacing()),
                max(1, (self.viewport().width() - 8) // metrics.horizontalAdvance("M")),
            ),
        )

    def keyPressEvent(self, e):
        key = e.key()
        if e.modifiers() & Qt.ControlModifier and e.modifiers() & Qt.ShiftModifier:
            if key == Qt.Key_C:
                return self.copy()
            if key == Qt.Key_V:
                self.pending.extend(QApplication.clipboard().text().encode()[:65536])
                return
        text = {
            Qt.Key_Return: "\r",
            Qt.Key_Enter: "\r",
            Qt.Key_Backspace: "\x7f",
            Qt.Key_Tab: "\t",
            Qt.Key_Left: "\x1b[D",
            Qt.Key_Right: "\x1b[C",
            Qt.Key_Up: "\x1b[A",
            Qt.Key_Down: "\x1b[B",
        }.get(key, e.text())
        if e.modifiers() & Qt.ControlModifier and 65 <= key <= 90:
            text = chr(key - 64)
        if len(self.pending) < 65536:
            self.pending.extend(text.encode())

    def pump(self):
        try:
            if self.pending:
                del self.pending[: os.write(master, self.pending)]
            data = os.read(master, 16384)
        except BlockingIOError:
            return
        except OSError:
            self.close()
            return
        if not data:
            self.close()
            return
        c = self.textCursor()
        c.movePosition(QTextCursor.End)
        self.escape_buffer = getattr(self, "escape_buffer", b"") + data
        if self.escape_buffer.endswith(
            (b"\x1b", b"\x1b[", b"\x1b[2", b"\x1b[2J", b"\x1b[2J\x1b", b"\x1b[2J\x1b[")
        ):
            return
        data, self.escape_buffer = self.escape_buffer, b""
        if b"\x1b[2J\x1b[H" in data:
            data = data.rsplit(b"\x1b[2J\x1b[H", 1)[1]
            self.clear()
            c = self.textCursor()
        for part in self.decoder.decode(data).replace("\r", "").splitlines(keepends=True):
            if "\b" not in part:
                c.insertText(part)
            else:
                for ch in part:
                    if ch == "\b":
                        c.deletePreviousChar()
                    else:
                        c.insertText(ch)
        self.setTextCursor(c)
        self.ensureCursorVisible()


class Editor(suite.Editor):
    def closeEvent(self, e):
        if (
            self.text.document().isModified()
            and QMessageBox.question(
                self,
                "PyEdit",
                "Discard unsaved changes?",
                QMessageBox.Discard | QMessageBox.Cancel,
                QMessageBox.Cancel,
            )
            != QMessageBox.Discard
        ):
            e.ignore()


def service(op, *args):
    # Never proxy file reads or writes through a privileged UI service.
    if op == "launch" and args[0] == "pyedit" and args[1].lower().endswith((".htm", ".html")):
        return request("launch", "pybrowser", args[1])
    if op == "track":
        return
    if op == "readtext":
        with open(args[0], "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError("Not a regular file")
            data = f.read(1048577)
            if len(data) > 1048576 or b"\0" in data:
                raise ValueError("Binary or oversized file")
            return data.decode()
    if op == "writetext":
        with open(args[0], "w") as f:
            f.write(args[1])
        return
    if op == "normalize":
        return os.path.normpath(os.path.join(args[1], args[0]))
    if op == "entries":
        with os.scandir(args[0]) as entries:
            names, dirs = [], []
            for entry in entries:
                names.append(entry.name)
                if entry.is_dir(follow_symlinks=False):
                    dirs.append(entry.name)
            return names, dirs
    if op == "meta":
        path = args[0]
        st = os.lstat(path) if len(args) > 1 else os.stat(path)
        mode = st.st_mode
        return dict(
            directory=stat.S_ISDIR(mode),
            size=st.st_size,
            mode=mode,
            uid=st.st_uid,
            gid=st.st_gid,
            link=stat.S_ISLNK(mode),
            special=not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)),
            program=bool(mode & 0o111) and stat.S_ISREG(mode),
            readonly=not os.access(path, os.W_OK) if len(args) == 1 else not mode & 0o222,
        )
    if op == "exists":
        return os.path.lexists(args[0])
    if op == "mkdir":
        return os.mkdir(args[0])
    if op == "move":
        return os.rename(*args)
    if op == "remove":
        return (os.rmdir if args[1] else os.unlink)(args[0])
    if op == "copyfile":
        import shutil

        return shutil.copyfile(*args)
    return request(op, *args)


request = suite.rpc
suite.rpc = service
suite.apps.update(pyterminal=Terminal, pyedit=Editor)
if name == "pybrowser":
    os.environ.update(
        QTWEBENGINEPROCESS_PATH="/bin/QtWebEngineProcess",
        QTWEBENGINE_RESOURCES_PATH="/usr/share/qt6/resources",
        QTWEBENGINE_LOCALES_PATH="/usr/share/qt6/translations/qtwebengine_locales",
        # V8's JIT requests writable executable pages. Keep PyKernel's W^X
        # enforcement and use V8's interpreter for web scripts.
        QTWEBENGINE_CHROMIUM_FLAGS=(
            "--disable-gpu --disable-dev-shm-usage --disable-quic "
            "--disable-background-networking --js-flags=--jitless"
        ),
        QT_QUICK_BACKEND="software",
        QT_OPENGL="software",
    )
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    from PySide6 import QtWebEngineWidgets

app = QApplication([name])
if name == "pybrowser":
    from pybrowser import BrowserWindow

    if web_channel is not None:
        from webview import Channel, Engine

        if not engine_pid:
            app.setQuitOnLastWindowClosed(False)
            worker = Engine(web_channel)
            sys.exit(app.exec())
        app.web_channel = Channel(web_channel)
        app.aboutToQuit.connect(web_channel.close)
    suite.apps[name] = BrowserWindow
if name not in suite.apps:
    import controls

    suite.apps.update(controls.apps)
window = suite.apps[name](path or None)
if name == "pysettings" and os.geteuid():
    window.hostname.setReadOnly(True)
if name == "pydisk" and os.geteuid():
    window.toggle.hide()
window.resize(int(width), int(height))
window.show()
sys.exit(app.exec())
