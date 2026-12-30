"""Drive the shell with QMP scancodes and verify focus, geometry and real pixels."""

from guest import DesktopGuest, ROOT, subprocess
import sys, shutil


def test_shell(g):
    g.key("meta_l")
    g.type("zzz")
    g.check("not d.menu_hits and d.search=='zzz'")
    g.key("esc")
    g.click(306, 721)
    g.type("edi")
    g.check("len(d.menu_hits)==1 and d.menu_hits[0][1]=='pyedit'")
    g.key("ret")
    original = g.window("pyedit")
    g.key("alt", "left")
    assert g.window("pyedit") == (0, 38, 512, 640)
    g.type("def squares(n):\n    for i in range(n):\n        print(i, i * i)\n\nsquares(8)\n")
    g.key("ctrl", "s")
    g.type("squares.py\n")
    g.check("a.path=='/home/user/squares.py' and not a.modified")
    g.key("ctrl", "alt", "right")
    g.check("a is None and d.workspace==1")
    g.click(375, 721)
    g.window("pyterminal")
    g.key("ctrl", "alt", "shift", "left")
    g.check("a.spec[0]=='pyterminal' and d.workspace==0 and len(d.local())==2")
    g.key("alt", "right")
    assert g.window("pyterminal") == (512, 38, 512, 640)
    g.move(964, 720)
    g.type("cd /home/user\nls\npython squares.py\n")
    g.check("'7 49' in a.output")
    g.shot("workspaces")
    g.click(160, 19)
    g.check("a is None and not d.local()")
    g.click(512, 19)
    g.check("d.menu_name=='Calendar' and d.date")
    g.move(960, 615)
    g.shot("calendar")
    g.key("esc")
    g.click(874, 19)
    g.window("pytop")
    g.close()
    g.click(954, 19)
    g.window("pysettings")
    g.close()
    g.click(128, 19)
    g.window("pyterminal")
    g.key("alt", "up")
    assert g.window("pyterminal") == (0, 38, 1024, 640)
    g.key("alt", "down")
    assert g.window("pyterminal") == (512, 38, 512, 640)
    g.close()
    g.key("alt", "down")
    assert g.window("pyedit") == original
    x, y, w, h = original
    g.click(x + 84, y + 16, 2)
    assert g.window("pyedit") == (0, 38, 1024, 640)
    g.key("alt", "down")
    g.drag(x + 84, y + 16, 0, 200)
    assert g.window("pyedit") == (0, 38, 512, 640)
    g.close()
    g.click(430, 721)
    x, y, _, _ = g.window("pyfiles")
    g.click(x + 80, y + 182)
    g.check("a.path=='/home/user' and 'squares.py' in a.names")
    g.close()
    for call in (
        "layer(b,1,0,0,1,1,bytearray(1),1,1,0,0,0,255,0,None)",
        "sprite(b,1,0,0,1,1,b,1,1,0)",
        "ramp(b,1,0,1,(0,0,-1,0))",
    ):
        source = "try:\n pyhal." + call + "\nexcept ValueError:\n print(4321)"
        g.cmd(
            'kpython -c "import pyhal; b=bytearray(4); exec('
            + "+chr(10)+".join(map(repr, source.splitlines()))
            + ')"',
            "4321",
        )
    assert g.healthy()["windows"] == 0
    print(
        "PASS launcher, workspaces, tiling, calendar, panel, sidebar and drawing bounds",
        g.checks,
        flush=True,
    )


with DesktopGuest(label="workspaces") as g:
    test_shell(g)
    g.power("shutdown")
if "--screenshots" in sys.argv:
    dest = ROOT / "build/screenshots"
    dest.mkdir(exist_ok=True)
    for name in ("workspaces", "calendar"):
        src = ROOT / "build" / ("desktop-" + name + ".ppm")
        subprocess.run(["python3", "tools/ppm-to-png.py", str(src)], check=True)
        shutil.copyfile(src.with_suffix(".png"), dest / src.with_suffix(".png").name)
