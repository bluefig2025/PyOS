"""PyBrowser 4.20.24. Recovered PySide6 controls shared by the PyOS port."""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QLineEdit, QToolBar

APP_NAME = "PyBrowser 4.20.24 (Stable)"
APP_VERSION = "4.20.24-stable"
APP_PRODUCT_NAME = "PyBrowser"
APP_DATA_NAME = "PyBrowser"
APP_BROWSER_PROGID = "PyBrowserHTML"
APP_BROWSER_CLIENT_ID = "PyBrowser"
APP_BROWSER_DESCRIPTION = "PyBrowser web browser"
HOME_URL = "https://www.startpage.com/"
SEARCH_ENGINES = {
    "DuckDuckGo": "https://duckduckgo.com/?q={query}",
    "Google": "https://www.google.com/search?q={query}",
    "Bing": "https://www.bing.com/search?q={query}",
    "Startpage": "https://www.startpage.com/sp/search?query={query}",
}


def pybrowser_user_agent_token():
    return f"""{APP_PRODUCT_NAME}/{APP_VERSION}"""


class Navigation:
    def _make_action(self, text, slot, shortcut=None):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(shortcut)
        action.triggered.connect(slot)
        return action

    def _build_toolbar(self):
        nav = QToolBar("Navigation")
        nav.setObjectName("NavigationToolbar")
        nav.setMovable(False)
        self.addToolBar(nav)
        self.navigation_toolbar = nav
        nav.addAction(self._make_action("Back", (lambda: self.current_browser().back())))
        nav.addAction(self._make_action("Forward", (lambda: self.current_browser().forward())))
        nav.addAction(self._make_action("Reload", (lambda: self.current_browser().reload())))
        nav.addAction(
            self._make_action(
                "Home", (lambda: self.navigate_to(self.settings_store.get("homepage")))
            )
        )
        nav.addSeparator()
        nav.addWidget(self.address_bar)
        nav.addSeparator()
        nav.addAction(
            self._make_action(
                "+ Tab", (lambda: self.add_new_tab(QUrl(self.settings_store.get("homepage")), True))
            )
        )

    def _build_find_toolbar(self):
        self.find_toolbar = QToolBar("Find")
        self.find_toolbar.setVisible(False)
        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText("Find in page")
        self.find_input.returnPressed.connect(self.find_next)
        self.find_toolbar.addWidget(self.find_input)
        self.find_toolbar.addAction(self._make_action("Next", self.find_next))
        self.find_toolbar.addAction(self._make_action("Prev", self.find_prev))
        self.find_toolbar.addAction(
            self._make_action("Close", (lambda: self.find_toolbar.setVisible(False)))
        )
        self.addToolBar(Qt.ToolBarArea.BottomToolBarArea, self.find_toolbar)

    def _internal_settings_url(self):
        return QUrl("pybrowser://settings")

    def _internal_bookmarks_url(self):
        return QUrl("pybrowser://bookmarks")

    def _internal_history_url(self):
        return QUrl("pybrowser://history")

    def show_find_toolbar(self):
        self.find_toolbar.setVisible(True)
        self.find_input.setFocus()
        self.find_input.selectAll()

    def find_next(self):
        self.current_browser().findText(self.find_input.text())
