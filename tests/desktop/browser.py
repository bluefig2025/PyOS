"""Exercise PyBrowser in a real guest, with an isolated web server and home disk."""

import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from guest import DesktopGuest, time, wait
from tools.data_disk import create


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.hits.append(self.path)
        if self.path == "/jump":
            self.send_response(302)
            self.send_header("Location", "/docs")
            self.end_headers()
            return
        title = "Second page" if self.path == "/two" else "Reader test"
        data = (
            f'<title>{title}</title><h1>{title}</h1><p><a href="/two">Next page</a></p>'
            '<p>PyOS test document</p><script src="/blocked"></script><img src="/pixel">'
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def title(g, expected, timeout=55):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        names = g.cmd("sh -c 'xwininfo -root -tree | grep -i pybrowser'")
        if expected in names:
            time.sleep(0.35)
            return
        time.sleep(0.4)
    g.shot("browser-failure")
    raise AssertionError((expected, names, g.info()))


def run(server, disks, medium):
    base = f"http://10.0.2.2:{server.server_port}"
    with DesktopGuest(medium, label="browser", disks=disks) as g:
        g.key("meta_l")
        wait(g, "d.menu_name=='Apps'")
        time.sleep(0.3)
        g.shot("browser-menu")
        g.type("pybrowser\n")
        wait(g, "a and a.app=='pybrowser'")
        title(g, "New Tab")
        g.shot("browser-start")
        # The reader must still block active resources when explicitly selected.
        g.key("ctrl", "shift", "r")
        time.sleep(0.4)
        g.key("ctrl", "l")
        g.type(base + "/jump\n")
        title(g, "Reader test")
        g.shot("browser-reader")
        assert server.hits == ["/jump", "/docs"], server.hits
        x, y, w, h = g.window("pybrowser")
        g.click(x + 50, y + 184)
        title(g, "Second page")
        g.click(x + 28, y + 66)
        title(g, "Reader test")
        g.key("ctrl", "d")
        time.sleep(1)
        g.shot("browser-bookmark")
        g.cmd("cat /home/user/PyBrowser/settings.json", "/docs")
        g.key("ctrl", "t")
        title(g, "New Tab")
        g.key("ctrl", "w")
        title(g, "Reader test")
        g.key("ctrl", "h")
        title(g, "History")
        x, y, w, h = g.window("pybrowser")
        g.click(x + 28, y + 66)
        title(g, "Reader test")
        g.key("ctrl", "b")
        title(g, "Bookmarks")
        g.shot("browser-bookmarks")
        print("PASS redirect, tabs, history and bookmarks")
        g.key("ctrl", "f")
        g.type("reader\n")
        time.sleep(0.5)
        g.healthy()
        g.close()
        wait(g, "not d.windows")
        if os.getenv("BROWSER_HTTPS"):
            g.cmd("pybrowser https://example.com/")
            title(g, "Example Domain", 32)
            g.shot("browser-https")
            g.close()
            wait(g, "not d.windows")
            print("PASS external HTTPS")
        g.cmd("sh -c 'echo \"<title>Local document</title><p>PyBrowser</p>\" > /tmp/test.html'")
        g.cmd("pyfiles")
        wait(g, "a and a.app=='pyfiles'")
        time.sleep(0.6)
        g.key("ctrl", "l")
        g.type("/tmp/test.html\n")
        title(g, "Local document")
        g.close()
        wait(g, "a and a.app=='pyfiles'")
        print("PASS local HTML from PyFiles")
        g.close()
        wait(g, "not d.windows")
        g.cmd("pybrowser " + base + "/two")
        title(g, "Second page")
        assert "/two" in server.hits
        g.healthy()
        g.power("shutdown")
    with patch.dict(os.environ, NETWORK="0"), DesktopGuest(
        medium, label="browser-reboot", disks=disks
    ) as g:
        g.cmd("pybrowser pybrowser://bookmarks")
        title(g, "Bookmarks")
        g.cmd("cat /home/user/PyBrowser/settings.json", "/docs")
        g.shot("browser-saved")
        g.healthy()
        g.power("shutdown")
        print("PASS saved bookmark after reboot")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, HTTPServer(
        ("127.0.0.1", 0), Site
    ) as server, patch.dict(os.environ, NETWORK="1"):
        path = Path(tmp) / "test.img"
        medium = "iso"
        if os.getenv("BROWSER_INSTALLED"):
            import shutil

            shutil.copyfile("build/test-images/PyOS-26.0-installed.img", path)
            medium = "installed"
        else:
            create(path)
        server.hits = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            run(server, [("virtio", path, False)], medium)
        finally:
            server.shutdown()
