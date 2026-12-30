"""Legacy Qt compositor smoke and interaction tests. All input goes through QEMU."""

import re
import subprocess
import time
from guest import DesktopGuest, ROOT, wait


def capture(g, name):
    g.shot(name)
    path = ROOT / "build" / ("desktop-" + name + ".ppm")
    subprocess.run(["python3", ROOT / "tools/ppm-to-png.py", path], check=True)
    dest = ROOT / "build/screenshots"
    dest.mkdir(exist_ok=True)
    (dest / path.with_suffix(".png").name).write_bytes(path.with_suffix(".png").read_bytes())


def start(g, name):
    g.cmd(name)
    wait(g, "a and a.app=='" + name + "' and a.external_surface and a.frames>0")
    time.sleep(0.25)
    print("Qt rendered", name, flush=True)
    return g.window(name)


def main():
    with DesktopGuest(legacy=True,label="qt-desktop") as g:
        wait(g, "d.qt")
        x, y, w, h = start(g, "pysettings")
        g.move(62, 46)
        capture(g, "qt-settings")
        g.click(x + 282, y + 120)
        g.click(x + w - 53, y + h - 24)
        wait(g, "d.settings[0]==1")
        g.click(x + 76, y + 191)
        time.sleep(0.5)
        capture(g, "qt-network")
        g.close()
        x, y, w, h = start(g, "pyterminal")
        g.type("python3 -c 'print(7*6)'\n")
        wait(g, "a and '42' in a.session.output and not a.session.job")
        g.type("netinfo\n")
        time.sleep(0.55)
        capture(g, "qt-terminal")
        g.close()
        x, y, w, h = start(g, "pyedit")
        g.type("print(6*7)\n")
        wait(g, "a and a.modified")
        g.click(x + w - 48, y + 64)
        wait(g, "c.fs.exists('/home/user/untitled.txt') and not a.modified")
        g.cmd("cat /home/user/untitled.txt", "print(6*7)")
        capture(g, "qt-editor")
        g.close()
        for name in ("pyfiles", "pytop", "pydisk", "pycalculator", "about"):
            start(g, name)
            if name == "pycalculator":
                g.type("21*2\n")
            time.sleep(0.3)
            capture(g, "qt-" + name)
            g.close()
            wait(g, "not d.windows")
        for i, source in enumerate(
            (
                "from PySide6.QtWidgets import QApplication,QPushButton",
                'app=QApplication([]);a=QPushButton("First");b=QPushButton("Second")',
                'a.setWindowTitle("One");b.setWindowTitle("Two");a.resize(425,200);b.resize(425,200)',
                "a.show();b.show();app.exec()",
            )
        ):
            g.cmd("echo '" + source + "' " + (">" if not i else ">>") + " /home/user/demo.py")
        g.cmd("qt /home/user/demo.py", "Qt PID")
        wait(
            g,
            "len(d.windows)==2 and len({w.pid for w in d.windows})==1 and all(w.frames for w in d.windows)",
        )
        g.key("alt", "left")
        g.key("alt", "tab")
        g.key("alt", "right")
        time.sleep(0.5)
        capture(g, "qt-multiple")
        g.close()
        wait(g, "len(d.windows)==1 and a.frames>0")
        g.close()
        wait(g, "not d.windows")
        pid = re.search("X11 PID ([0-9]+)", g.cmd("x11-mini")).group(1)
        wait(g, "a and a.app=='x11' and a.frames>0")
        g.click(430, 370)
        time.sleep(0.5)
        g.cmd("output " + pid, "X11 frame 1")
        capture(g, "x11")
        g.key("a")
        wait(g, "not d.windows")
        assert "x11" not in g.cmd("ps")
        g.healthy()
        g.power("shutdown")
    print(
        "PASS Qt apps, settings change, PyShell, document save, multiple surfaces, X11 drawing and input"
    )


if __name__ == "__main__":
    main()
