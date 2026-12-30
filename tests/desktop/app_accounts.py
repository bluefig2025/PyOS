"""Verify top-level X client credentials on disposable root and ordinary desktops."""

from unittest.mock import patch
import time

from guest import DesktopGuest, wait
from reboot import command, test_boot


def check_apps(g, uid):
    g.check(f"d.server.uid == d.server.gid == {uid}")
    for name in (
        "pyfiles pyedit pytop pysettings pycalculator about pydisk qt pybrowser "
        "pyservices pylogs pypackages pydisks pynetwork pymonitor pyusers pyarchive "
        "pyimage pyinstaller pyterminal"
    ).split():
        g.cmd(f'kpython -c "from kernel.main import context as c;c.desktop.launch({name!r})"')
        wait(g, f"a and a.app=='{name}'", 60)
        g.check(f"d.clients[a.pid][0].uid == d.clients[a.pid][0].gid == {uid}")
        if name in ("pyusers", "pypackages", "pyservices", "pyinstaller"):
            grant = uid == 0 and name != "pyinstaller"
            g.check(f"bool(getattr(d.clients[a.pid][0].xservice,'authorized',False))=={grant}")
        print("PASS", name, "UID and GID", uid, flush=True)
        time.sleep(0.25)
        g.close()
        wait(g, "not d.windows and not d.clients", 30)
    g.healthy()
    g.power("shutdown")


if __name__ == "__main__":
    with patch.object(test_boot, "command", command), DesktopGuest("iso", label="root-apps") as g:
        check_apps(g, 0)
    with DesktopGuest("iso", label="user-apps") as g:
        check_apps(g, 1000)
