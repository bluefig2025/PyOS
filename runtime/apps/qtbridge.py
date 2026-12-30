"""Bridge Qt's offscreen platform to independent PyDesktop top levels."""

import ctypes, json, os, runpy, sys
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer, QObject
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

raw = ctypes.CDLL(None).syscall
raw.restype = ctypes.c_long
raw.argtypes = [ctypes.c_long, ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_long]
execute = QApplication.exec
buffer = ctypes.create_string_buffer(16384)
surfaces = {}
serial = 0
dirty = set()


class Watch(QObject):
    def eventFilter(self, obj, event):
        if event.type() in (QEvent.UpdateRequest, QEvent.Show, QEvent.Resize):
            dirty.add(obj)
        return False


class Surface:
    def __init__(self, window):
        global serial
        serial += 1
        self.wid = serial
        self.pressed = None
        self.title = None
        self.window = window
        self.watch = Watch(window)
        window.installEventFilter(self.watch)
        self.created = raw(600, None, window.width(), window.height(), serial) == 0
        dirty.add(window)

    def update(self):
        window = self.window
        if not self.created:
            return
        n = raw(601, buffer, len(buffer), 0, self.wid)
        if n <= 0:
            window.close()
            return
        width, height, events = json.loads(buffer.raw[:n])
        if window.windowTitle() != self.title:
            self.title = window.windowTitle()
            raw(603, (self.title or "Qt").encode(), 0, 0, self.wid)
        if (window.width(), window.height()) != (width, height):
            window.resize(width, height)
            dirty.add(window)
        for kind, *args in events:
            dirty.add(window)
            if kind == "activate":
                window.activateWindow()
            elif kind == "refresh":
                if hasattr(window, "refresh"):
                    window.refresh()
            elif kind == "wheel":
                x, y, dx, dy = args
                pos = QPoint(x, y)
                target = window.childAt(pos) or window
                QApplication.sendEvent(target, QWheelEvent(
                    QPointF(target.mapFrom(window, pos)), QPointF(window.mapToGlobal(pos)),
                    QPoint(), QPoint(-120 * dx, -120 * dy), Qt.NoButton, Qt.NoModifier,
                    Qt.NoScrollPhase, False,
                ))
            elif kind in ("text", "key"):
                text = args[0]
                target = window.focusWidget() or window
                mods = Qt.NoModifier
                if kind == "key":
                    if args[1]:
                        mods |= Qt.ControlModifier
                    if args[2]:
                        mods |= Qt.ShiftModifier
                key = (
                    ord(text.upper())
                    if len(text) == 1
                    else getattr(
                        Qt.Key,
                        "Key_"
                        + dict(
                            ENTER="Return",
                            ESC="Escape",
                            BACKSPACE="Backspace",
                            PAGEUP="PageUp",
                            PAGEDOWN="PageDown",
                        ).get(text, text.title()),
                        0,
                    )
                )
                if kind == "key" and args[1] and 0 < key < 27:
                    key += 64
                for typ in (QEvent.KeyPress, QEvent.KeyRelease):
                    QApplication.sendEvent(
                        target,
                        QKeyEvent(
                            typ,
                            key,
                            mods,
                            text if kind == "text" else "\r" if text == "ENTER" else "",
                        ),
                    )
            else:
                pos = QPoint(*args)
                target = self.pressed or window.childAt(pos) or window
                if kind == "MOUSE_DOWN":
                    self.pressed = target
                    if target.focusPolicy() & Qt.ClickFocus:
                        target.setFocus(Qt.MouseFocusReason)
                if kind == "MOUSE_UP":
                    self.pressed = None
                local = QPointF(target.mapFrom(window, pos))
                typ = {
                    "MOUSE_DOWN": QEvent.MouseButtonPress,
                    "MOUSE_UP": QEvent.MouseButtonRelease,
                }.get(kind, QEvent.MouseMove)
                button = Qt.NoButton if typ == QEvent.MouseMove else Qt.LeftButton
                QApplication.sendEvent(
                    target,
                    QMouseEvent(
                        typ,
                        local,
                        QPointF(window.mapToGlobal(pos)),
                        button,
                        Qt.LeftButton if self.pressed else Qt.NoButton,
                        Qt.NoModifier,
                    ),
                )
        if not window.isVisible() or window not in dirty:
            return
        dirty.discard(window)
        image = window.grab().toImage().convertToFormat(QImage.Format_RGB32)
        if image.width() != width or image.height() != height:
            image = image.scaled(width, height)
        if raw(602, bytes(image.constBits()), width, height, self.wid) < 0:
            dirty.add(window)


def refresh():
    roots = [w for w in QApplication.topLevelWidgets() if w.isVisible() and not w.parent()]
    for w in roots:
        if w not in surfaces:
            surfaces[w] = Surface(w)
        surfaces[w].update()
    for w in list(surfaces):
        if w not in roots:
            s = surfaces.pop(w)
            dirty.discard(w)
            raw(604, None, 0, 0, s.wid)


def start():
    timer = QTimer()
    timer.timeout.connect(refresh)
    timer.start(45)
    return execute()


QApplication.exec = staticmethod(start)
QApplication.exec_ = staticmethod(start)
sys.argv = sys.argv[1:]
if sys.argv[:1] == ["--builtin"]:
    import suite

    suite.main(*sys.argv[1:])
elif sys.argv:
    sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
    runpy.run_path(sys.argv[0], run_name="__main__")
else:
    runpy.run_module("pulse", run_name="__main__")
