"""Inject digitizer samples before the guest input worker on both desktops."""

import os
from unittest.mock import patch

from guest import DesktopGuest, wait


def gestures(g):
    g.cmd('kpython -c "from kernel.main import context as c; '
          "c.test_pid=c.desktop.launch('xclient',argv=[],exe='/bin/xclient').pid\"")
    wait(g, "a and a.app=='x11'")
    output = "__import__('kernel.processes',fromlist=['status']).status(c.test_pid)[10]"
    wait(g, "b'X11 frame 0' in " + output, 6)

    def inject(samples):
        g.cmd('kpython -c "from kernel.main import context as c; '
              'c.hw.touch[0].q=' + repr(samples) + '"')
        wait(g, "not c.hw.touch[0].q")

    def pair(x, y):
        return ("contacts", ((3, x, y), (7, x + 9000, y)), False, 0)

    up = ("contacts", (), False, 0)
    start = pair(20000, 30000)
    inject([start, pair(20000, 32500), up])
    wait(g, "b'X11 button 5' in " + output, 6)
    inject([start, pair(17500, 30000), up])
    wait(g, "b'X11 button 6' in " + output, 6)
    inject([start, up])
    wait(g, "b'X11 button 3' in " + output, 6)
    g.check("(d.pointer.x,d.pointer.y)==(267,376) and not d.input.mouse.buttons")
    g.key("a")
    wait(g, "not d.windows")


def test(classic):
    name = "touch-classic" if classic else "touch-x"
    with patch.dict(os.environ, PYOS_CLASSIC=str(int(classic))), DesktopGuest(label=name) as g:
        assert ("X.Org DISPLAY=:0" in g.info()) == (not classic)
        g.cmd("pyhardware --power", "ACPI fixed button")
        g.qcmd("system_powerdown")
        wait(g, "d.menu_name=='System' and c.hw.power_button.count==1")
        g.key("esc")
        wait(g, "d.menu_name is None")
        g.cmd(
            'kpython -c "from kernel.main import context as c; '
            "c.hw.touch.append(type('Demo',(),{'poll':lambda s:s.q.pop(0) if s.q else None,"
            "'q':[('screen',16384,32768,1),('screen',-1,-1,0)]})()); "
            'print(len(c.hw.touch))"', "\n1\n"
        )
        wait(g, "(d.input.mouse.x,d.input.mouse.y,d.input.mouse.buttons)==(255,383,0)")
        if not classic:
            wait(g, "(d.pointer.x,d.pointer.y)==(255,383)")
        g.cmd(
            'kpython -c "from kernel.main import context as c; '
            "c.hw.touch[0].q=[('relative',12,-7,0)]\""
        )
        wait(g, "(d.input.mouse.x,d.input.mouse.y)==(267,376)")
        if not classic:
            wait(g, "(d.pointer.x,d.pointer.y)==(267,376)")
            gestures(g)
        g.power("shutdown")
        print("PASS", name)


if __name__ == "__main__":
    test(False)
    test(True)
