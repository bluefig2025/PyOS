from guest import DesktopGuest, ROOT, time, subprocess
import argparse, shutil


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    with DesktopGuest() as g:
        clean = g.shot("clean")
        initial = g.stats()
        g.cmd(
            'kpython -c "from graphics import Surface; s=Surface(8,8); s.fill(123); s.rect(-3,-2,4,4,7); s.scroll(1,0); print(s.pixel(0,1),s.pixel(0,0),s.pixel(1,1))"',
            "7 0 123",
        )
        g.click(50, 19)
        assert g.shot("launcher") != clean
        g.click(311, 277)
        x, y, w, h = g.window("pyterminal")
        g.move(960, 630)
        for line in ["version", "uname", "mkdir /tmp/demo", "cd /tmp/demo", "touch notes.txt", "ls"]:
            g.type(line + "\n")
        g.check(f"'PyOS {g.version}' in a.output and 'x86_64 PyKernel' in a.output and 'notes.txt' in a.output")
        g.cmd("ls /tmp/demo", "notes.txt")
        g.shot("terminal")
        g.type("python\nprint(2+2)\n")
        g.check("'4' in a.output and a.repl is not None")
        g.key("ctrl", "d")
        g.drag(x + 120, y + 16, x + 45, y - 36)
        assert g.window("pyterminal") == (x - 75, y - 52, w, h)
        x, y, w, h = g.window("pyterminal")
        g.drag(x + w - 6, y + h - 6, x + w + 34, y + h + 14)
        assert g.window("pyterminal") == (x, y, w + 40, h + 20)
        print("Terminal, mouse drag and resize passed", flush=True)
        x, y, w, h = g.window("pyterminal")
        g.click(x + w - 100, y + 16)
        assert "WAITING" in g.info()
        g.click(375, 721)
        assert g.window("pyterminal") == (x, y, w, h)
        g.click(x + w - 64, y + 16)
        assert g.window("pyterminal") == (0, 38, 1024, 640)
        g.shot("maximized-window")
        g.click(960, 54)
        assert g.window("pyterminal") == (x, y, w, h)
        g.click(487, 721)
        ex, ey, ew, eh = g.window("pyedit")
        g.type("print('Hello from PyDesktop')\nprint(6*7)\n")
        g.key("ctrl", "s")
        g.type("demo.py\n")
        g.check("a.path=='/home/user/demo.py' and not a.modified")
        g.cmd("cat /home/user/demo.py", "print('Hello from PyDesktop')")
        g.key("ctrl", "a")
        g.key("ctrl", "c")
        g.key("ctrl", "x")
        g.check("a.area.text=='' and a.modified")
        g.key("ctrl", "v")
        g.key("ctrl", "z")
        g.key("ctrl", "y")
        g.check("a.area.text==c.fs.read(a.path)")
        g.move(967, 615)
        g.shot("multiple-windows")
        g.key("alt", "tab")
        g.window("pyterminal")
        g.type("python /home/user/demo.py\n")
        g.check("'Hello from PyDesktop' in a.output and '42' in a.output")
        g.close()
        g.close()
        assert g.stats()["graphics"] == initial["graphics"]
        g.move(512, 384)
        restored = g.shot("restored")
        assert restored[1024 * 38 * 3 :] == clean[1024 * 38 * 3 :], "window or cursor trails"
        print("Window controls, clipboard, editor and terminal execution passed", flush=True)
        g.click(430, 721)
        x, y, w, h = g.window("pyfiles")

        def row(name):
            listing = g.cmd(
                "kpython -c \"from kernel.main import context as c; print(c.desktop.active().names.index('"
                + name
                + "'))\""
            )
            return y + 141 + int(listing.splitlines()[1]) * 30

        g.click(x + 232, row("home"), 2)
        g.click(x + 232, row("user"), 2)
        g.check("a.path=='/home/user' and 'demo.py' in a.names")
        g.click(x + 232, row("demo.py"), 2)
        g.window("pyedit")
        g.check("a.area.text==c.fs.read('/home/user/demo.py') and a.path=='/home/user/demo.py'")
        g.move(957, 605)
        g.shot("editor")
        g.type("unsaved")
        g.close()
        g.check("a.modified and a.dialog is not None")
        g.key("esc")
        g.check("a.modified and a.dialog is None")
        g.close()
        g.key("ret")
        g.window("pyfiles")
        g.check("not c.fs.read('/home/user/demo.py').startswith('unsaved')")
        g.click(x + 370, y + 62)
        g.type("projects\n")
        g.click(x + 460, y + 62)
        g.type("note\n")
        g.cmd("ls /home/user", "projects")
        g.click(x + 232, row("note"))
        g.click(x + 135, y + h - 64)
        g.type("readme.txt\n")
        g.cmd("ls /home/user", "readme.txt")
        g.click(x + 232, row("readme.txt"))
        g.click(x + 226, y + h - 64)
        g.type("backup\n")
        g.click(x + 232, row("backup"))
        g.click(x + 317, y + h - 64)
        g.type("projects/copy\n")
        g.cmd("ls /home/user/projects", "copy")
        g.click(x + 232, row("readme.txt"))
        g.move(948, 637)
        g.shot("files")
        g.click(x + 410, y + h - 64)
        g.key("esc")
        g.check("c.fs.exists('/home/user/readme.txt')")
        g.click(x + 410, y + h - 64)
        g.key("ret")
        g.cmd("cat /home/user/readme.txt", "no such file")
        g.close()
        print(
            "File browser navigation, create, open, rename, copy, move, confirm and delete passed",
            flush=True,
        )
        g.cmd("pytop")
        time.sleep(0.12)
        g.check("a.stats[:3]==__import__('pyhal').memory()[:3] and a.stats[4]==d.memory()")
        g.cmd('kpython -c "from kernel.main import context as c; a=c.desktop.active(); a.old=a.stats"')
        time.sleep(1.3)
        g.check("a.stats[-1]>a.old[-1] and 0<a.stats[3]<=__import__('pyhal').memory()[3]")
        g.shot("system-monitor")
        g.close()
        g.cmd("pysettings")
        x, y, w, h = g.window("pysettings")
        before = g.shot("light")
        g.click(x + 490, y + 201)
        g.click(x + 355, y + 116)
        g.move(960, 634)
        g.cmd("cat /etc/desktop.conf", "1 0 1 ")
        after = g.shot("settings")
        strip = slice(1024 * 48 * 3, 1024 * 80 * 3)
        # The preference write can complete before the compositor presents.
        for _ in range(12):
            if before[strip] != after[strip]:
                break
            after = g.shot("settings")
        assert before[strip] != after[strip]
        g.close()
        g.cmd("pycalculator")
        x, y, w, h = g.window("pycalculator")
        g.type("12.5/2\n")
        g.check("a.expr=='6.25'")
        g.type("/0\n")
        g.check("a.error=='Division by zero'")
        for i in (0, 12, 11, 13, 15):
            g.click(x + 48 + (i % 4) * 98, y + 128 + (i // 4) * 62)
        g.check("a.expr=='3'")
        g.shot("calculator")
        g.close()
        g.cmd("about")
        g.shot("about")
        g.window("about")
        g.close()
        g.key("meta_l")
        g.check("d.menu_name=='Apps'")
        g.key("esc")
        g.click(720, 400, button="right")
        g.check("d.menu_name=='Desktop'")
        g.key("esc")
        g.restart()
        g.check("d.settings[2]==1 and c.fs.exists('/home/user/demo.py')")
        g.healthy()
        print(
            "PASS guest desktop interaction (%d observed command and framebuffer checks)" % g.checks,
            flush=True,
        )
        g.power("shutdown")
    if args.screenshots:
        dest = ROOT / "build/screenshots"
        dest.mkdir(exist_ok=True)
        for name in (
            "clean",
            "launcher",
            "terminal",
            "files",
            "editor",
            "system-monitor",
            "settings",
            "multiple-windows",
            "maximized-window",
            "about",
            "calculator",
        ):
            src = ROOT / "build" / ("desktop-" + name + ".ppm")
            subprocess.run(["python3", "tools/ppm-to-png.py", str(src)], check=True)
            shutil.copyfile(src.with_suffix(".png"), dest / src.with_suffix(".png").name)


if __name__ == "__main__":
    main()
