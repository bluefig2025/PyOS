"""Full-display X.Org boot, real Qt clients and PTY keyboard input."""

from guest import DesktopGuest, wait, time
from qt_desktop import capture
import sys, re


def click_dock(g, app):
    # The dock is centered and grows with the app list. Query its actual layout
    # before injecting a real pointer click, including on small screens.
    output = g.cmd(
        'kpython -c "from kernel.main import context as c;d=c.desktop;'
        "print([(d.dock_rect[0]+x+24,d.dock_rect[1]+32) for i,x in d.dock_items "
        f"if i>=0 and d.registry[i][0]=='{app}'][0])" + '"'
    )
    point = re.search(r"\((\d+), (\d+)\)", output)
    assert point, output
    g.click(*map(int, point.groups()))


def smoke(g):
    g.contains(g.info(), "X.Org DISPLAY=:0")
    response = g.cmd("sh -c 'xdpyinfo | grep dimensions'")
    for _ in range(20):
        pid = re.search(r"PID (\d+) still running", response)
        if not pid:
            break
        response = g.cmd("wait " + pid.group(1))
    g.contains(response, f"{g.width}x{g.height} pixels")
    click_dock(g, "pyterminal")
    wait(g, "a and a.app=='pyterminal'", 100)
    g.type("touch /tmp/terminal\n")
    wait(g, "c.fs.exists('/tmp/terminal')", 60)
    g.close()
    wait(g, "not d.windows and not d.clients")
    g.healthy()


def partial_rows(g):
    # A one-pixel tail, an empty row and disjoint runs at a nonzero offset.
    # Keep the scratch rectangle clear of the pointer, clock and dock.
    before = g.shot("damage-base")
    flags = [0, 1, 0, 0, 0, 0, 1, 0, 1, 1, 1, 1]
    pixels = 32 + 33 + 65
    script = "import pyhal; from kernel.main import context as c; d=c.desktop; "
    g.cmd(
        'kpython -c "' + script +
        "print(pyhal.present(bytearray([0,0,255,0])*(d.w*84),17,80,65,4,bytearray("
        + str(flags) + ')))"',
        f"\n{pixels * 4}\n",
    )
    after = g.shot("damage-runs")
    g.cmd('kpython -c "' + script + 'pyhal.present(d.back.data,17,80,65,4)"')
    expected = bytearray(before)
    for row in range(4):
        for col in range(65):
            if flags[row * 3 + col // 32]:
                pos = ((80 + row) * g.width + 17 + col) * 3
                expected[pos:pos + 3] = b"\xff\x00\x00"
    region = slice(79 * g.width * 3, 85 * g.width * 3)
    assert after[region] == expected[region]
    assert g.shot("damage-restored")[region] == before[region]
    print("PASS partial framebuffer rows and byte accounting", flush=True)


def cursor(g):
    def shape(hx, hy):
        wait(g, f"(d.pointer.xhot,d.pointer.yhot)==({hx},{hy})", 10)

    def position(x, y):
        g.move(x, y)
        wait(g, f"(d.pointer.x,d.pointer.y)==({x},{y})", 10)

    shape(1, 1)
    before = g.shot("cursor-default")
    for name, hx, hy in (("watch", 15, 9), ("X_cursor", 7, 7), ("left_ptr", 1, 1)):
        g.cmd(f"sh -c 'xsetroot -cursor_name {name}'")
        shape(hx, hy)
    position(514, 386)
    position(0, 0)
    position(1023, 767)
    position(392, 352)
    away = g.shot("cursor-away")
    position(512, 384)
    after = g.shot("cursor-return")
    # Exclude the live clock and CPU display.
    start = 40 * g.width * 3
    assert before[start:] != away[start:] and before[start:] == after[start:]
    g.cmd("pyedit")
    wait(g, "a and a.app=='pyedit'")
    shape(4, 8)
    x, y, _, _ = g.window("pyedit")
    position(x + 130, y + 14)
    for button, hot in (("left", 8), ("right", 14)):
        g.press(True, button)
        shape(hot, hot)
        g.press(False, button)
        shape(1, 1)
    g.close()
    wait(g, "not d.windows and not d.clients")
    g.cmd("pysettings")
    wait(g, "a and a.app=='pysettings'")
    time.sleep(0.45)
    g.click(269, 258)
    g.click(564, 285)
    g.click(774, 612)
    wait(g, "d.settings[4]==2")
    position(892, 364)
    shape(7, 7)
    g.shot("cursor-settings")
    g.close()
    wait(g, "not d.windows and not d.clients")
    g.restart()
    shape(7, 7)
    print("PASS X cursor font, edge clipping, trails, Qt, grabs and saved pointer", flush=True)


def desktop(g):
    g.contains(g.info(), "X.Org DISPLAY=:0")
    g.cmd("sh -c 'xdpyinfo | grep dimensions'", "1024x768 pixels")
    g.key("meta_l")
    wait(g, "d.menu_name=='Apps'")
    g.cmd("sh -c 'xwininfo -root -tree'", "PyOS Menu")
    g.type("pyterminal\n")
    wait(g, "a and a.app=='pyterminal'")
    g.type("tty\n")
    time.sleep(0.4)
    g.type("id\n")
    time.sleep(0.4)
    g.type("stty size\n")
    time.sleep(0.4)
    g.type("touch /tmp/terminal\n")
    wait(g, "c.fs.exists('/tmp/terminal')")
    g.cmd("sh -c 'ls /dev/pts'", "\n0\n")
    x, y, w, h = g.window("pyterminal")
    g.drag(x + 50, y + 12, 78, 84)
    wait(g, "a.rect[:2]==(28,72)")
    click_dock(g, "pysettings")
    wait(g, "a and a.app=='pysettings'")
    result = g.cmd("sh -c 'xwininfo -root -tree'")
    for title in ("PyOS Dock", "PyOS Panel", "PyTerminal", "Settings"):
        g.contains(result, title)
    g.drag(278, 139, 431, 172)
    time.sleep(0.25)
    capture(g, "xmain")
    g.key("alt", "right")
    wait(g, "a and a.rect[0]==512 and a.w==510")
    g.key("alt", "down")
    wait(g, "a and a.w==630")
    g.click(158, 17)
    wait(g, "d.workspace==1 and not a")
    g.cmd("startx xclock", ":0 PID")
    wait(g, "a and a.workspace==1")
    g.cmd("sh -c 'xwininfo -root -tree'", "xclock")
    g.click(130, 17)
    wait(g, "a and a.workspace==0")
    g.key("alt", "tab")
    time.sleep(0.25)
    g.close()
    wait(g, "len(d.windows)==2")
    g.close()
    wait(g, "not a and len(d.windows)==1")
    g.click(158, 17)
    wait(g, "a and a.workspace==1")
    g.close()
    wait(g, "not d.windows and not d.clients")
    print("PASS shared X root, PTY, drag, workspace switch, Xlib and Qt", flush=True)
    for name in ("pyfiles", "pyedit", "pytop", "pycalculator", "pydisk", "about", "qt"):
        g.cmd(name)
        wait(g, f"a and a.app=='{name}'", 20)
        g.close()
        wait(g, "not d.windows and not d.clients")
        print("PASS", name, flush=True)
    g.key("ctrl", "alt", "t")
    wait(g, "a and a.app=='pyterminal'")
    g.type("pysettings\n")
    wait(g, "a and a.app=='pysettings'")
    g.close()
    wait(g, "a and a.app=='pyterminal'")
    g.close()
    wait(g, "not d.windows and not d.clients")
    g.cmd("useradd outsider", "uid=1001")
    g.cmd("runas outsider xdpyinfo", "unable to open display")
    g.healthy()
    g.restart()
    g.contains(g.info(), "DISPLAY=:0")
    g.healthy()
    print("PASS display isolation and restart", flush=True)


if __name__ == "__main__":
    if "--modes" in sys.argv:
        for medium, accel, mode in [
            ("iso", None, "1024x768"),
            ("iso", None, "800x600"),
            ("iso", None, "1280x720"),
            ("iso", None, "1280x800"),
            ("iso", None, "1920x1080"),
            ("iso", "tcg", "1024x768"),
        ]:
            with DesktopGuest(medium, accel, mode, "xmain-" + (accel or mode)) as g:
                smoke(g)
                g.power("shutdown")
                print("PASS", medium, accel, mode, flush=True)
    else:
        with DesktopGuest(label="xmain") as g:
            partial_rows(g)
            desktop(g)
            cursor(g)
            g.power("shutdown")
