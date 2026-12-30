"""Boot the real live ISO as secondary master on a PIIX IDE controller."""

from unittest.mock import patch
from guest import DesktopGuest, wait
import test_boot
from tools.run import command


def ide(*args, **kwargs):
    opts = command(*args, **kwargs)
    opts[opts.index("q35")] = "pc"
    opts[opts.index("ide-cd,bus=ide.5,drive=live,bootindex=1")] = (
        "ide-cd,bus=ide.1,unit=0,drive=live,bootindex=1"
    )
    return opts


with patch.object(test_boot, "command", ide), DesktopGuest("iso", label="ide-test") as g:
    assert b"IDE 1:0 PyOS live CD" in g.log
    g.contains(g.info(), "X.Org DISPLAY=:0")
    g.cmd("cat /proc/iso", "ISO9660 APPS.BIN")
    g.cmd("cat /etc/os-release", "BUILD_ID=")
    g.cmd("pyfiles")
    wait(g, "a and a.app=='pyfiles'")
    g.key("ctrl", "l")
    g.type("/etc/os-release\n")
    wait(g, "a and a.app=='pyedit'")
    g.shot("ide-release")
    g.healthy()
    print("PASS IDE 1:0 boot, ISO archive, X.Org, PyFiles and PyEdit")
