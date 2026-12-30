"""UEFI boot policies and live-media checks, only disposable QEMU guests."""

import os, sys, re, tempfile, hashlib
from pathlib import Path
from unittest.mock import patch
from test_boot import Guest, PROMPT, TIMEOUT, ROOT

sys.path.insert(0, str(ROOT / "tests/desktop"))
from guest import DesktopGuest, wait
from tools.data_disk import create


class Menu(Guest):
    keys = ()

    def until(self, pattern, timeout=TIMEOUT):
        if self.keys and pattern is PROMPT:
            start = super().until(re.compile(b"Automatic boot in"), timeout)
            for key in self.keys:
                if key == "down":
                    self.qcmd("human-monitor-command", {"command-line": "sendkey down 25"})
                    __import__("time").sleep(0.15)
                else:
                    self.keyboard(key)
            self.keys = ()
            return start + super().until(pattern, timeout)
        return super().until(pattern, timeout)


def test():
    for idx, (keys, expected) in enumerate(
        (
            (("5", "\n"), "text"),
            (("e", "nosmp", "\n"), "nosmp"),
            (("down", "\n"), "safe_graphics"),
            (("6", "\n"), "verbose hardware_probe"),
            (("7", "\n"), "ramboot=minimal verbose"),
        )
    ):
        with patch.dict(os.environ, PYOS_MENU="1"):
            machine = Menu("iso", label="menu" + str(idx), graphical=True)
            machine.keys = keys
            with machine as g:
                g.cmd("cat /proc/cmdline", expected)
                g.power("shutdown")
                print("PASS UEFI keyboard", expected)
    with (
        patch.dict(os.environ, PYOS_MENU="1"),
        Guest("iso", label="menu-timeout", graphical=True) as g,
    ):
        assert b"Automatic boot in" in g.log
        assert b"Boot options: \r\n" in g.log
        g.power("shutdown")
        print("PASS menu timeout")
    for options, mem in (
        ("ramboot=minimal verbose", "768M"),
        ("ramboot=full", "1024M"),
        ("ramboot=full ramboot=minimal", "2048M"),
    ):
        with (
            patch.dict(os.environ, PYOS_BOOT_OPTIONS=options, MEMORY=mem),
            Guest("iso", label="recovery-" + mem, graphical=True) as g,
        ):
            g.cmd("desktop-info", "desktop inactive")
            g.cmd("pyhardware --storage", '"protected": true')
            if mem == "1024M":
                assert b"RAM boot unavailable" in g.log
            if mem == "2048M":
                assert b"Invalid boot parameters" in g.log
            g.power("shutdown")
            print("PASS recovery", options, mem)
    if os.getenv("PROFILE", "full") in ("minimal", "core"):
        return
    with (
        patch.dict(os.environ, PYOS_BOOT_OPTIONS="installer"),
        DesktopGuest("iso", label="installer-menu") as g,
    ):
        wait(g, "a and a.app=='pyinstaller'")
        g.check("not c.hw.disks")
        g.power("shutdown")
        print("PASS installer UI only")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "scratch.img"
        create(path)

        def digest():
            with path.open("rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest()

        before = digest()
        for medium, opts, res in (
            ("iso", "ramboot=full nousb", "1024x768"),
            ("usb", "chromebook ramboot=full", "800x600"),
            ("usb", "chromebook", "800x600"),
        ):
            with (
                patch.dict(os.environ, PYOS_BOOT_OPTIONS=opts),
                DesktopGuest(
                    medium,
                    resolution=res,
                    label="hw-" + medium + str(len(opts)),
                    disks=[("virtio", path, False)],
                ) as g,
            ):
                g.check("not c.hw.disks and not c.fs.disks")
                g.cmd("pyhardware --storage", '"RAM"' if "ramboot" in opts else '"ISO"')
                if medium == "usb":
                    g.cmd("cat /proc/cpuinfo", "active CPUs 1")
                    g.cmd("pyhardware --usb", "keyboard")
                    g.move(446, 326)
                    wait(g, "(d.pointer.x,d.pointer.y)==(446,326)")
                    g.key("ctrl", "alt", "t")
                    wait(g, "a and a.app=='pyterminal'")
                    g.type("touch /tmp/usb\n")
                    wait(g, "c.fs.exists('/tmp/usb')")
                else:
                    g.qcmd("human-monitor-command", {"command-line": "eject -f live"})
                    assert not any(
                        d.get("inserted") and d.get("device") == "live"
                        for d in g.qcmd("query-block")
                    )
                    g.cmd("pyfiles")
                    wait(g, "a and a.app=='pyfiles'")
                g.healthy()
                g.power("shutdown")
            assert digest() == before
            print("PASS protected", medium, opts, res, flush=True)


if __name__ == "__main__":
    test()
