"""Embedded Qt WebEngine tabs for the root desktop. Only the UI runs as root."""

import ctypes as ct
import json
import os
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QWindow
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from browser_reader import web_url


def encoded(url):
    return bytes(url.toEncoded()).decode("ascii")


class Channel:
    """One private socketpair per browser, with bounded, nonblocking messages."""

    def __init__(self, sock):
        self.sock = sock
        self.sock.setblocking(False)
        self.pending = bytearray()
        self.data = bytearray()
        self.views = {}
        self.timer = QTimer()
        self.timer.timeout.connect(self.pump)
        self.timer.start(30)

    def send(self, key, op, *args):
        if len(self.pending) < 262144:
            self.pending.extend(json.dumps([key, op, *args]).encode() + b"\n")

    def pump(self):
        try:
            if self.pending:
                del self.pending[: self.sock.send(self.pending)]
            part = self.sock.recv(32768)
            if not part:
                raise EOFError
            self.data.extend(part)
            while b"\n" in self.data:
                line, _, self.data = self.data.partition(b"\n")
                self.receive(*json.loads(line))
            if len(self.data) > 262144:
                raise ValueError("oversized message")
        except BlockingIOError:
            return
        except (EOFError, OSError, ValueError, TypeError, RecursionError):
            self.timer.stop()
            self.sock.close()
            if isinstance(self, Engine):
                QApplication.quit()
            else:
                for view in list(self.views.values()):
                    view.tab.error("The web engine stopped. Reopen PyBrowser to retry.")

    def receive(self, key, op, *args):
        view = self.views.get(key)
        if view:
            view.receive(op, *args)


class BrowserShortcuts:
    """Register the window's existing menu accelerators across embedded X clients."""

    def __init__(self, owner):
        self.x = x = ct.CDLL("libX11.so.6")
        x.XOpenDisplay.restype = ct.c_void_p
        self.display = d = ct.c_void_p(x.XOpenDisplay(None))
        if not d:
            raise RuntimeError("Could not open X display for PyBrowser shortcuts")
        self.bindings = {}
        xid = ct.c_ulong(owner.winId())
        for action in owner.findChildren(QAction):
            seq = action.shortcut().toString()
            if not seq.startswith("Ctrl+"):
                continue
            symbol = seq[-1].lower()
            if symbol == "+":
                symbol = "="
            code = x.XKeysymToKeycode(d, ord(symbol))
            if not code:
                continue
            modifiers = 4 | int("Shift+" in seq or seq.endswith("++"))
            self.bindings[code, modifiers] = action
            for locks in (0, 2, 16, 18):
                x.XGrabKey(d, code, modifiers | locks, xid, 0, 1, 1)
        x.XFlush(d)
        self.timer = QTimer(owner)
        self.timer.timeout.connect(self.poll)
        self.timer.start(35)
        QApplication.instance().aboutToQuit.connect(self.close)

    def poll(self):
        # XEvent is 24 longs. XKeyEvent.state and keycode follow its
        # coordinates on the guest's LP64 ABI.
        event = (ct.c_uint * 48)()
        while self.display and self.x.XPending(self.display):
            self.x.XNextEvent(self.display, ct.byref(event))
            if event[0] == 2:
                action = self.bindings.get((event[21], event[20] & 5))
                if action:
                    action.trigger()

    def close(self):
        self.timer.stop()
        if self.display:
            self.x.XCloseDisplay(self.display)
            self.display = None


class Engine(Channel):
    """The unprivileged Qt client owns every Chromium page and its history."""

    def receive(self, key, op, *args):
        from pybrowser import WebPage

        if op == "create":
            assert os.geteuid() != 0
            parent = QWindow.fromWinId(key)
            view = QWebEngineView()
            view.setPage(WebPage(view))
            view.settings().setAttribute(QWebEngineSettings.FocusOnNavigationEnabled, False)
            view.setWindowFlags(Qt.FramelessWindowHint | Qt.X11BypassWindowManagerHint)
            view.winId()
            view.host = parent
            view.windowHandle().setParent(parent)
            self.views[key] = view

            def state():
                h = view.history()
                start = max(0, h.currentItemIndex() - 39)
                items = [encoded(i.url()) for i in h.items()[start:start + 80]]
                self.send(key, "history", items, h.currentItemIndex() - start)

            def finished(ok):
                state()
                self.send(key, "finished", ok, view.title()[:160])

            def popup(request):
                if request.isUserInitiated() and request.requestedUrl().scheme() in ("https", "http"):
                    self.send(key, "popup", encoded(request.requestedUrl()))

            view.titleChanged.connect(lambda text: self.send(key, "title", text[:160]))
            view.urlChanged.connect(lambda url: self.send(key, "url", encoded(url)))
            view.loadStarted.connect(lambda: self.send(key, "started"))
            view.loadFinished.connect(finished)
            view.page().renderProcessTerminated.connect(lambda *_: self.send(key, "failed"))
            view.page().newWindowRequested.connect(popup)
            view.resize(*args)
            view.show()
            return
        view = self.views.get(key)
        if not view:
            return
        if op == "close":
            del self.views[key]
            view.stop()
            view.deleteLater()
        elif op == "resize":
            view.resize(*args)
        elif op == "load":
            view.load(QUrl(web_url(args[0])))
        elif op in ("reload", "back", "forward"):
            getattr(view, op)()
        elif op == "zoom":
            view.setZoomFactor(args[0])
        elif op == "find":
            view.findText(args[0], QWebEnginePage.FindBackward if args[1] else QWebEnginePage.FindFlags())


class EmbeddedView(QWidget):
    """A native X parent for an unprivileged page. The UI owns all file paths."""

    def __init__(self, tab, channel):
        super().__init__(tab)
        self.tab = tab
        if not hasattr(tab.owner, "x_shortcuts"):
            tab.owner.x_shortcuts = BrowserShortcuts(tab.owner)
        self.channel = channel
        self.location = QUrl()
        self.label = ""
        self.entries = ([], -1)
        self.zoom = 1.0
        self.setFocusPolicy(Qt.StrongFocus)
        self.key = int(self.winId())
        channel.views[self.key] = self
        self.send("create", self.width(), self.height())

    def send(self, op, *args):
        self.channel.send(self.key, op, *args)

    def receive(self, op, *args):
        if op == "title":
            self.label = str(args[0])[:160]
            self.tab.caption(self.label)
        elif op in ("url", "popup"):
            try:
                value = web_url(args[0])
            except ValueError:
                return
            if op == "url":
                self.location = QUrl(value)
                self.tab.changed(self.location)
            else:
                self.tab.owner.add_new_tab(value, True)
        elif op == "history":
            try:
                self.entries = ([web_url(item) for item in args[0][:80]], int(args[1]))
            except ValueError:
                return
            self.tab.sync_history()
            self.tab.owner.refresh()
        elif op == "started":
            self.tab.started()
        elif op == "finished":
            self.label = str(args[1])[:160]
            self.tab.finished(args[0])
        elif op == "failed":
            self.tab.terminated(None, None)

    def resizeEvent(self, event):
        if hasattr(self, "key"):
            self.send("resize", self.width(), self.height())

    def url(self):
        return self.location

    def title(self):
        return self.label

    def history(self):
        return self.entries

    def load(self, url):
        self.send("load", encoded(url))

    def back(self):
        self.send("back")

    def forward(self):
        self.send("forward")

    def reload(self):
        self.send("reload")

    def zoomFactor(self):
        return self.zoom

    def setZoomFactor(self, value):
        self.zoom = value
        self.send("zoom", value)

    def findText(self, text, flags):
        self.send("find", text, bool(flags))

    def stop(self):
        self.channel.views.pop(self.key, None)
        self.send("close")
