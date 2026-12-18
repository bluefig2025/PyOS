"""Present one Qt top-level widget in a PyDesktop window."""

import ctypes
import json
import runpy
import sys
import os
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QImage, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

call = ctypes.CDLL(None).syscall
call.restype = ctypes.c_long
execute = QApplication.exec
buffer = ctypes.create_string_buffer(16384)
pressed = None
last = None
title = None


def refresh():
    global pressed, last, title
    roots = [w for w in QApplication.topLevelWidgets() if w.isVisible() and not w.parent()]
    if not roots:
        return
    window = roots[0]
    n = call(601, buffer, ctypes.c_long(len(buffer)))
    if n <= 0:
        return
    width, height, events = json.loads(buffer.raw[:n])
    if window.windowTitle() != title:
        title = window.windowTitle()
        call(603, (title or "Qt").encode())
    window.resize(width, height)
    for kind, *args in events:
        if kind in ("text", "key"):
            text = args[0]
            target = QApplication.focusWidget() or window
            key = (
                ord(text.upper())
                if kind == "text"
                else getattr(
                    Qt.Key,
                    "Key_"
                    + dict(ENTER="Return", ESC="Escape", BACKSPACE="Backspace").get(
                        text, text.title()
                    ),
                    0,
                )
            )
            for typ in (QEvent.KeyPress, QEvent.KeyRelease):
                QApplication.sendEvent(
                    target, QKeyEvent(typ, key, Qt.NoModifier, text if kind == "text" else "")
                )
        else:
            pos = QPoint(*args)
            target = pressed or window.childAt(pos) or window
            if kind == "MOUSE_DOWN":
                pressed = target
            if kind == "MOUSE_UP":
                pressed = None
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
                    Qt.LeftButton if pressed else Qt.NoButton,
                    Qt.NoModifier,
                ),
            )
    if not window.isVisible():
        return
    image = window.grab().toImage().convertToFormat(QImage.Format_RGB32)
    if image.width() != width or image.height() != height:
        image = image.scaled(width, height)
    data = bytes(image.constBits())
    if data != last and call(602, data, ctypes.c_long(width), ctypes.c_long(height)) == 0:
        last = data


def start():
    timer = QTimer()
    timer.timeout.connect(refresh)
    timer.start(60)
    return execute()


QApplication.exec = staticmethod(start)
QApplication.exec_ = staticmethod(start)
sys.argv = sys.argv[1:]
if sys.argv:
    sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
    runpy.run_path(sys.argv[0], run_name="__main__")
else:
    runpy.run_module("pulse", run_name="__main__")
