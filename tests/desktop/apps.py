"""Exercise shared libraries, Python threads, pip, TCP and Qt in the real VM."""

import hashlib
import http.server
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch

from guest import DesktopGuest, ROOT
from test_boot import Guest, PROMPT
from tools.data_disk import create


def python_guest(disks):
    with Guest(label="apps-offline", disks=disks) as g:
        g.cmd("netinfo", "Network offline")
        g.cmd(
            "python3 -c \"import ctypes,ssl,os;print(os.uname().sysname,ctypes.CDLL('libm.so.6')._name,ssl.OPENSSL_VERSION)\"",
            "\nPyOS libm.so.6 OpenSSL",
        )
        g.cmd(
            'python3 -c "import threading,time; x=[]; ts=[threading.Thread(target=lambda: (time.sleep(.02),x.append(threading.get_native_id()))) for i in range(5)]; [t.start() for t in ts]; [t.join() for t in ts]; print(len(set(x)))"',
            "\n5\n",
        )
        g.send("python3\r")
        prompt = re.compile(rb">>> $")
        g.until(prompt)
        g.send("x = 21\r")
        g.until(prompt)
        g.send("x * 2\r")
        g.contains(g.until(prompt), "\n42\n")
        g.send("\x04")
        g.until(PROMPT)
        g.cmd("mount", "/home fat32 rw")
        g.cmd(
            "pip install --no-index /wheels/packaging-25.0-py3-none-any.whl",
            "Successfully installed packaging-25.0",
        )
        g.cmd("echo $?", "\n0\n")
        g.power("shutdown")
    with Guest(label="apps-reload", disks=disks) as g:
        g.cmd('python3 -c "import packaging;print(packaging.__version__)"', "\n25.0\n")
        g.power("shutdown")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200, "PyOS-local")
        self.end_headers()


def network():
    with (
        http.server.HTTPServer(("127.0.0.1", 0), Handler) as server,
        patch.dict(os.environ, NETWORK="1"),
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with Guest(label="apps-net") as g:
                g.cmd("netinfo", "10.0.2.15/24")
                g.cmd(
                    "python3 -c \"import urllib.request as u;print(u.urlopen('http://10.0.2.2:%d/',timeout=6).reason)\""
                    % server.server_port,
                    "\nPyOS-local\n",
                )
                g.power("shutdown")
        finally:
            server.shutdown()


def qt():
    with DesktopGuest(label="apps-qt") as g:
        pid = re.search(r"Qt PID (\d+)", g.cmd("qt")).group(1)
        x, y, w, h = g.window("qt")

        def digest(text):
            expected = hashlib.sha256(text.encode()).hexdigest()
            for _ in range(60):
                time.sleep(0.25)
                output = g.cmd("output " + pid)
                if expected in output:
                    return
            raise AssertionError(output)

        digest("Hello from PyOS")
        g.check("a.frames>0 and a.title=='Fingerprint'")
        g.shot("qt")
        g.type("abcd")
        g.click(x + w - 92, y + 220)
        digest("Hello from PyOSabcd")
        g.close()
        g.check("not d.windows")
        g.cmd("echo 'from PySide6.QtWidgets import QApplication,QPushButton' > /home/user/demo.py")
        g.cmd(
            "echo 'app=QApplication([]);w=QPushButton();w.setWindowTitle(\"Script\");w.show();app.exec()' >> /home/user/demo.py"
        )
        g.cmd("qt /home/user/demo.py", "Qt PID")
        for _ in range(80):
            time.sleep(0.2)
            if "\nTrue\n" in g.cmd(
                "kpython -c \"from kernel.main import context as c; a=c.desktop.active();print(bool(a and a.frames and a.title=='Script'))\""
            ):
                break
        else:
            raise AssertionError("Qt script did not render")
        g.close()
        g.healthy()
        g.power("shutdown")
    path = ROOT / "build/desktop-qt.ppm"
    subprocess.run(["python3", ROOT / "tools/ppm-to-png.py", path], check=True)
    dest = ROOT / "dist/screenshots"
    dest.mkdir(exist_ok=True)
    (dest / "desktop-qt.png").write_bytes(path.with_suffix(".png").read_bytes())


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, NETWORK="0"):
        disk = Path(temp) / "home.img"
        create(disk)
        python_guest([("virtio", disk, False)])
        network()
        qt()
    print(
        "PASS shared libraries, 5 worker threads, REPL, persistent pip install, TCP, Qt keyboard and mouse"
    )
