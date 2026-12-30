"""Run real Qt and XRandR changes against a throwaway QEMU disk."""

import pathlib
import tempfile
import sys
from guest import DesktopGuest, time, wait
from tools.data_disk import create

MODES = [
    (800, 600),
    (1024, 768),
    (1280, 720),
    (1280, 800),
    (1360, 768),
    (1440, 900),
    (1600, 900),
    (1920, 1080),
]


def verify(g, mode):
    w, h = mode
    wait(g, f"(d.w,d.h)==({w},{h}) and not d.display.pending and d.pointer.serial")
    time.sleep(0.7)
    g.width, g.height = mode
    g.x, g.y = w // 2, h // 2
    g.shot(f"display-{w}x{h}")
    g.cmd("sh -c 'xdpyinfo | grep dimensions'", f"{w}x{h} pixels")
    g.check(f"d.input.mouse.w=={w} and d.input.mouse.h=={h} and d.back.bounds==(0,0,{w},{h})")
    print("PASS X root, scanout and input", mode, flush=True)


def show(g):
    g.cmd("pysettings")
    wait(g, "a and a.app=='pysettings'")
    time.sleep(0.7)
    x, y, w, h = g.window("pysettings")
    g.click(x + 68, y + 117)
    time.sleep(0.4)


def preview(g, index):
    x, y, w, h = g.window("pysettings")
    g.click(x + w - 26, y + 87)
    time.sleep(0.2)
    if index == 3 and g.width == 1024 and y > 70:
        g.shot("resolution-options")
    g.key("home")
    for i in range(index):
        g.key("down")
    g.key("ret")
    time.sleep(0.25)
    g.click(x + w - 50, y + 32 + h - 24)
    verify(g, MODES[index])
    x, y, w, h = g.window("pysettings")
    assert y + h + 34 <= g.height - (76 if g.height < 680 else 90)
    if index == 7:
        g.shot("display-confirm")


def answer(g, keep=True):
    x, y, w, h = g.window("pysettings")
    g.click(x + (275 if keep else 490), y + 135)
    wait(g, "d.display.owner is None")
    time.sleep(0.55)


def run(guest, disks):
    with DesktopGuest(guest, label="modes", disks=disks) as g:
        g.cmd("pyterminal")
        wait(g, "a and a.app=='pyterminal'")
        show(g)
        g.shot("display-settings")
        g.check("len(d.windows)==2")
        preview(g, 3)
        answer(g)
        g.cmd("cat /etc/display.cfg", "1024 768 1280 800")
        preview(g, 7)
        answer(g, False)
        verify(g, MODES[3])
        print("PASS manual revert")
        preview(g, 0)
        wait(g, "d.display.owner is None", 25)
        verify(g, MODES[3])
        print("PASS timeout")
        for i in [2, 4, 5, 6, 0, 1, 3]:
            preview(g, i)
            answer(g)
        preview(g, 1)
        g.close()
        wait(g, "d.display.owner is None")
        verify(g, MODES[3])
        wait(g, "a and a.app=='pyterminal'")
        g.type("touch /tmp/still-running\n")
        wait(g, "c.fs.exists('/tmp/still-running')")
        g.healthy()
        g.power("shutdown")
    reboot = DesktopGuest(guest, label="restored-mode", disks=disks)
    reboot.width, reboot.height = MODES[3]  # Keep 1024x768 firmware request.
    with reboot as g:
        verify(g, MODES[3])
        g.healthy()
        g.power("shutdown")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "test.img"
        if "--installed" in sys.argv:
            import shutil

            shutil.copyfile("build/test-images/PyOS-26.0-installed.img", path)
            medium = "installed"
        else:
            create(path)
            medium = "iso"
        run(medium, [("virtio", path, False)])
