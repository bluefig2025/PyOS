"""PyBrowser for the PyOS X desktop, using the recovered navigation controls."""

from html import escape
import json
from pathlib import Path
import queue
import threading
from urllib.parse import urlsplit

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QTextDocument, QTextCursor, QImage, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QTabWidget,
    QStackedWidget,
    QTextBrowser,
)

from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView

from browser_navigation import (
    APP_PRODUCT_NAME,
    APP_VERSION,
    HOME_URL,
    SEARCH_ENGINES,
    Navigation,
    pybrowser_user_agent_token,
)
from browser_reader import address, read_page, web_url, START, INTERNAL


class SettingsStore:
    def __init__(self, base_dir, defaults):
        self.path = base_dir / "settings.json"
        self.defaults = defaults
        self.data = dict(defaults)
        self.load()

    def load(self):
        try:
            with self.path.open(encoding="utf-8") as src:
                obj = json.loads(src.read(65536))
            if obj.get("search_engine") in SEARCH_ENGINES:
                self.set("search_engine", obj["search_engine"])
            home = obj.get("homepage", START)
            if home == START or web_url(home):
                self.set("homepage", home)
            for title, url in obj.get("bookmarks", [])[:64]:
                if isinstance(title, str) and isinstance(url, str) and web_url(url):
                    self.data["bookmarks"].append([title[:160], url])
        except (OSError, ValueError, AttributeError, TypeError, RecursionError):
            pass

    def get(self, key):
        return self.data.get(key, self.defaults.get(key))

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        self.path.parent.mkdir(exist_ok=True)
        data = json.dumps(self.data, indent=2)
        if len(data) > 65536:
            raise ValueError("Bookmark storage is full")
        temp = self.path.with_suffix(".tmp")
        temp.write_text(data, encoding="utf-8")
        temp.replace(self.path)


def links(items):
    return "".join(
        '<p><a href="' + escape(url) + '">' + escape(title) + "</a></p>" for title, url in items
    )


def fetch(box, token, url):
    try:
        result = read_page(
            url, pybrowser_user_agent_token() + " (PyOS; Reader)", url.startswith("/")
        )
        box.put((token, result, None))
    except Exception as error:
        box.put((token, None, str(error) or type(error).__name__))


class WebPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        if not main:
            return url.scheme() not in ("file", "pybrowser", "qrc")
        try:
            web_url(bytes(url.toEncoded()).decode("ascii"))
            return True
        except ValueError:
            return False

    def chooseFiles(self, *args):
        return []


class ReaderView(QTextBrowser):
    def loadResource(self, kind, url):
        if url.toString() == "pybrowser://logo" and self.tab.location == START:
            return self.tab.owner.logo
        return None


class BrowserTab(QStackedWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.visits = []
        self.index = -1
        self.location = ""
        self.title = ""
        self.token = None
        self.reader = ReaderView()
        self.reader.tab = self
        self.reader.setOpenLinks(False)
        self.reader.setOpenExternalLinks(False)
        self.reader.anchorClicked.connect(self.follow)
        self.reader.document().setDocumentMargin(22)
        self.addWidget(self.reader)
        self.web = None
        self.loading = False
        self.reader_mode = False

    def open_web(self, url):
        if self.web is None:
            self.web_start = self.index
            from PySide6.QtWidgets import QApplication

            channel = getattr(QApplication.instance(), "web_channel", None)
            if channel:
                from webview import EmbeddedView

                self.web = EmbeddedView(self, channel)
            else:
                view = self.web = QWebEngineView()
                view.setPage(WebPage(view))
                view.titleChanged.connect(self.caption)
                view.urlChanged.connect(self.changed)
                view.loadStarted.connect(self.started)
                view.loadFinished.connect(self.finished)
                view.page().newWindowRequested.connect(self.popup)
                view.page().renderProcessTerminated.connect(self.terminated)
            self.addWidget(self.web)
        self.setCurrentWidget(self.web)
        self.loading = True
        self.caption("Loading…")
        if self.web.url() == QUrl(url):
            self.web.reload()
        else:
            self.web.load(QUrl(url))
        self.web.setFocus()

    def popup(self, request):
        url = request.requestedUrl()
        if request.isUserInitiated() and url.scheme() in ("http", "https"):
            self.owner.add_new_tab(url, True)

    def started(self):
        self.loading = True
        self.owner.refresh()

    def changed(self, url):
        if url.scheme() not in ("http", "https"):
            return
        value = bytes(url.toEncoded()).decode("ascii")
        self.location = value
        self.sync_history()
        self.owner.refresh()

    def sync_history(self):
        # Mirror Chromium's actual navigation entries, including redirects
        # and same-document changes, after the local pages in this tab.
        if not self.web:
            return
        history = self.web.history()
        if isinstance(history, tuple):
            items, index = history
            if items and 0 <= index < len(items):
                self.visits = self.visits[: self.web_start] + items
                self.index = self.web_start + index
        elif history.count() and history.currentItemIndex() >= 0:
            items = [bytes(item.url().toEncoded()).decode("ascii") for item in history.items()]
            self.visits = self.visits[: self.web_start] + items
            self.index = self.web_start + history.currentItemIndex()

    def finished(self, ok):
        self.loading = False
        if not self.web:
            return
        self.sync_history()
        self.caption(self.web.title() or ("Could not open page" if not ok else self.location))
        if ok:
            self.owner.history = ([[self.title, self.location]] + self.owner.history)[:100]

    def terminated(self, status, code):
        if self.web:
            self.error("The web renderer exited. Reload to retry or switch to Reader mode.")

    def release_web(self):
        if self.web:
            view, self.web = self.web, None
            self.loading = False
            view.stop()
            self.removeWidget(view)
            view.deleteLater()

    def zoomIn(self):
        if self.web:
            self.web.setZoomFactor(min(4, self.web.zoomFactor() + 0.1))
        else:
            self.reader.zoomIn()

    def zoomOut(self):
        if self.web:
            self.web.setZoomFactor(max(0.3, self.web.zoomFactor() - 0.1))
        else:
            self.reader.zoomOut()

    def follow(self, link):
        value = bytes(link.toEncoded()).decode("ascii")
        if value in INTERNAL and self.location in INTERNAL:
            self.owner.navigate_to(value)
        elif link.scheme() in ("http", "https"):
            self.load(value)

    def back(self):
        if self.web and self.index > self.web_start:
            return self.web.back()
        if self.index > 0:
            self.index -= 1
            self.reload()

    def forward(self):
        if self.web and self.index + 1 < len(self.visits):
            return self.web.forward()
        if self.index + 1 < len(self.visits):
            self.index += 1
            self.reload()

    def reload(self):
        if self.index >= 0:
            self.load(self.visits[self.index], False)

    def load(self, url, push=True):
        if push:
            self.visits = self.visits[: self.index + 1] + [url]
            self.visits = self.visits[-80:]
            self.index = len(self.visits) - 1
        self.location = url
        if self == self.owner.current_browser():
            self.owner.address_bar.setModified(False)
        self.token = None
        if not self.reader_mode and url not in INTERNAL and not url.startswith("/"):
            self.open_web(web_url(url))
            return
        self.release_web()
        if url in INTERNAL:
            title, html = self.owner.internal(url)
            self.render(title, html)
            return
        if self.owner.pending >= 4:
            self.error("Four requests are already running. Try Reload in a moment.")
            return
        self.token = object()
        self.render("Loading…", "<h3>Loading…</h3>" + escape(url))
        worker = threading.Thread(
            target=fetch, args=(self.owner.results, self.token, url), daemon=True
        )
        try:
            worker.start()
            self.owner.pending += 1
        except RuntimeError as exc:
            self.error(str(exc))

    def render(self, title, html):
        self.release_web()
        self.setCurrentWidget(self.reader)
        self.reader.setHtml(html)
        self.caption(title)

    def caption(self, title):
        title = " ".join(title.split())[:160]
        self.title = title
        index = self.owner.tabs.indexOf(self)
        if index < 0:
            return
        self.owner.tabs.setTabText(index, title[:30].replace("&", "&&"))
        self.owner.tabs.setTabToolTip(index, self.location)
        if self == self.owner.current_browser():
            self.owner.refresh()

    def error(self, message):
        self.token = None
        self.render(
            "Could not open page",
            "<h2>Could not open page</h2><p>"
            + escape(message)
            + "</p><p>Check the address and your connection in Settings → Network.</p>",
        )

    def findText(self, text, backward=False):
        if not text:
            return
        if self.web:
            self.web.findText(
                text, QWebEnginePage.FindBackward if backward else QWebEnginePage.FindFlags()
            )
            return
        flags = QTextDocument.FindBackward if backward else QTextDocument.FindFlags()
        if not self.reader.find(text, flags):
            self.reader.moveCursor(QTextCursor.End if backward else QTextCursor.Start)
            if not self.reader.find(text, flags):
                self.owner.statusBar().showMessage("No matches", 3000)


class BrowserWindow(QMainWindow, Navigation):
    def __init__(self, path):
        super().__init__()
        self.logo = QImage("/usr/share/pyos/pybrowser.png")
        self.setWindowIcon(QIcon("/usr/share/pyos/pybrowser.png"))
        self.settings_store = SettingsStore(
            Path.home() / "PyBrowser",
            {"homepage": START, "search_engine": "DuckDuckGo", "bookmarks": []},
        )
        self.history = []
        self.results = queue.SimpleQueue()
        self.pending = 0
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.switched)
        self.setCentralWidget(self.tabs)
        self.address_bar = QLineEdit()
        self.address_bar.setObjectName("AddressBar")
        self.address_bar.setPlaceholderText("Type URL or search")
        self.address_bar.returnPressed.connect(lambda: self.navigate_to(self.address_bar.text()))
        self._build_toolbar()
        self._build_find_toolbar()
        self._build_menu()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(100)
        self.add_new_tab(path or self.settings_store.get("homepage"), True)

    def _build_menu(self):
        def menu(title, entries):
            m = self.menuBar().addMenu(title)
            for item in entries:
                m.addAction(self._make_action(*item))

        menu(
            "&File",
            [
                ("New Tab", lambda: self.add_new_tab(START, True), "Ctrl+T"),
                ("Close Tab", lambda: self.close_tab(self.tabs.currentIndex()), "Ctrl+W"),
                ("Exit", self.close, "Ctrl+Q"),
            ],
        )
        menu(
            "&Tools",
            [
                ("Open Location...", self.focus_address, "Ctrl+L"),
                ("Find in Page", self.show_find_toolbar, "Ctrl+F"),
                ("Settings", self.settings),
            ],
        )
        menu(
            "&View",
            [
                ("Reload", lambda: self.current_browser().reload(), "Ctrl+R"),
                ("Toggle Reader Mode", self.toggle_reader, "Ctrl+Shift+R"),
                ("Back", lambda: self.current_browser().back(), "Ctrl+["),
                ("Forward", lambda: self.current_browser().forward(), "Ctrl+]"),
                ("Zoom In", lambda: self.current_browser().zoomIn(), "Ctrl++"),
                ("Zoom Out", lambda: self.current_browser().zoomOut(), "Ctrl+-"),
            ],
        )
        menu(
            "&History",
            [
                (
                    "History Manager",
                    lambda: self.navigate_to(self._internal_history_url()),
                    "Ctrl+H",
                ),
                ("Clear History", self.clear_history),
            ],
        )
        menu(
            "&Bookmarks",
            [
                ("Add Bookmark", self.bookmark, "Ctrl+D"),
                (
                    "Bookmark Manager",
                    lambda: self.navigate_to(self._internal_bookmarks_url()),
                    "Ctrl+B",
                ),
                ("Remove Current Bookmark", lambda: self.bookmark(True)),
            ],
        )
        menu(
            "&Help",
            [
                (
                    "About",
                    lambda: QMessageBox.about(
                        self,
                        APP_PRODUCT_NAME,
                        "PyBrowser "
                        + APP_VERSION
                        + " for PyOS<br>Qt WebEngine with JavaScript and WebM video.<br>Use View to switch to the text reader.",
                    ),
                )
            ],
        )

    def toggle_reader(self):
        tab = self.current_browser()
        tab.reader_mode = not tab.reader_mode
        tab.reload()

    def current_browser(self):
        return self.tabs.currentWidget()

    def focus_address(self):
        self.address_bar.setFocus()
        self.address_bar.selectAll()

    def find_prev(self):
        self.current_browser().findText(self.find_input.text(), True)

    def add_new_tab(self, url, switch):
        tab = BrowserTab(self)
        i = self.tabs.addTab(tab, "New Tab")
        if switch:
            self.tabs.setCurrentIndex(i)
        if isinstance(url, str) and url.startswith("/"):
            tab.load(url)
        else:
            self.navigate_to(url)
        if tab.location == START:
            self.focus_address()

    def close_tab(self, index):
        if self.tabs.count() == 1:
            self.close()
            return
        tab = self.tabs.widget(index)
        tab.release_web()
        self.tabs.removeTab(index)
        tab.deleteLater()

    def navigate_to(self, value):
        if isinstance(value, QUrl):
            value = bytes(value.toEncoded()).decode("ascii")
        if value == "pybrowser://settings":
            self.settings()
            return
        try:
            provider = self.settings_store.get("search_engine")
            engine = SEARCH_ENGINES[provider]
            if provider == "DuckDuckGo" and self.current_browser().reader_mode:
                engine = "https://html.duckduckgo.com/html/?q={query}"
            url = address(value or self.settings_store.get("homepage"), engine)
            self.current_browser().load(url)
        except ValueError as error:
            self.statusBar().showMessage(str(error), 5000)

    def switched(self, index):
        self.address_bar.setModified(False)
        self.refresh()

    def refresh(self):
        tab = self.current_browser()
        if tab is None:
            return
        if not self.address_bar.hasFocus() or not self.address_bar.isModified():
            self.address_bar.setText("" if tab.location == START else tab.location)
        # PyWM reads the legacy X11 WM_NAME property.
        title = tab.title.encode("ascii", "ignore").decode().strip()
        self.setWindowTitle((title + " - " if title else "") + APP_PRODUCT_NAME)
        actions = self.navigation_toolbar.actions()
        actions[0].setEnabled(tab.index > 0)
        actions[1].setEnabled(tab.index + 1 < len(tab.visits))
        self.statusBar().showMessage(
            "Loading…"
            if tab.token or tab.loading
            else (
                "Reader mode    ·    "
                if tab.reader_mode or tab.location.startswith("/")
                else "Qt WebEngine    ·    "
            )
            + self.settings_store.get("search_engine")
        )

    def poll(self):
        while not self.results.empty():
            token, result, error = self.results.get()
            self.pending -= 1
            for i in range(self.tabs.count()):
                tab = self.tabs.widget(i)
                if tab.token is not token:
                    continue
                tab.token = None
                if error:
                    tab.error(error)
                else:
                    url, title, html = result
                    tab.location = tab.visits[tab.index] = url
                    if not url.startswith("/"):
                        self.history = ([[title, url]] + self.history)[:100]
                    tab.render(title, html)
                break

    def internal(self, url):
        if url == "pybrowser://bookmarks":
            items = self.settings_store.get("bookmarks")
            return "Bookmarks", "<h2>Bookmarks</h2>" + (
                links(items) or "Press Ctrl+D on a web page to save it."
            )
        if url == "pybrowser://history":
            return "History", "<h2>History</h2>" + (
                links(self.history) or "No web pages opened in this window."
            )
        return "New Tab", (
            '<center><img src="pybrowser://logo" width="128" height="128">'
            "<h1>PyBrowser</h1>"
            "<p>Press <b>Ctrl+L</b> to enter an address or search the web.</p>"
            '<p><a href="' + HOME_URL + '">Startpage</a> &nbsp; · &nbsp; '
            '<a href="https://en.wikipedia.org/wiki/Main_Page">Wikipedia</a> &nbsp; · &nbsp; '
            '<a href="https://docs.python.org/3/">Python documentation</a></p>'
            '<p><a href="pybrowser://bookmarks">Bookmarks</a> &nbsp; · &nbsp; '
            '<a href="pybrowser://history">History</a> &nbsp; · &nbsp; '
            '<a href="pybrowser://settings">Settings</a></p></center>'
        )

    def clear_history(self):
        self.history.clear()
        self.navigate_to("pybrowser://history")

    def save(self, message):
        try:
            self.settings_store.save()
        except (OSError, ValueError) as error:
            message = "Changes kept in memory only. " + str(error)
        self.statusBar().showMessage(message, 5000)

    def bookmark(self, remove=False):
        tab = self.current_browser()
        if tab.token or urlsplit(tab.location).scheme not in ("https", "http"):
            self.statusBar().showMessage("Open a web page first", 3000)
            return
        items = [item for item in self.settings_store.get("bookmarks") if item[1] != tab.location]
        if not remove:
            if len(items) >= 64:
                self.statusBar().showMessage("Remove a bookmark first", 3000)
                return
            items.insert(0, [tab.title, tab.location])
        self.settings_store.set("bookmarks", items)
        self.save("Bookmark removed" if remove else "Bookmark saved")

    def settings(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("PyBrowser Settings")
        layout = QFormLayout(dlg)
        home = QLineEdit(self.settings_store.get("homepage"))
        home.setMinimumWidth(280)
        search = QComboBox()
        search.addItems(list(SEARCH_ENGINES))
        search.setCurrentText(self.settings_store.get("search_engine"))
        layout.addRow("Homepage", home)
        layout.addRow("Search engine", search)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addRow(buttons)
        if dlg.exec():
            value = home.text().strip() or START
            try:
                if value != START:
                    web_url(value)
            except ValueError as error:
                self.statusBar().showMessage(str(error), 4000)
                return
            self.settings_store.set("homepage", value)
            self.settings_store.set("search_engine", search.currentText())
            self.save("Settings saved")
