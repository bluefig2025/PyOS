"""Exercise the Windows launcher's X session mode and a real in-process QEMU reset."""

from unittest.mock import patch
import re
import time

from guest import DesktopGuest, wait
import test_boot


def command(*args, **kwargs):
    argv = original(*args, **kwargs)
    # The ordinary boot harness expects QEMU to exit on reset. This test
    # deliberately stays connected to the same VM through the next boot.
    argv.remove("-no-reboot")
    option = argv.index("-fw_cfg") + 1
    assert argv[option] == "name=opt/pyos,string=G1024x768"
    argv[option] = "name=opt/pyos,string=R1024x768"
    return argv


original = test_boot.command


def terminal(g, uid):
    g.key("ctrl", "alt", "t")
    wait(g, "a and a.app=='pyterminal'")
    time.sleep(0.6)
    g.type("id\n")
    g.type("id -u ")
    g.key("shift", "dot")
    g.type(" /tmp/terminal-uid\n")
    wait(g, f"c.fs.exists('/tmp/terminal-uid') and c.fs.read('/tmp/terminal-uid').strip()=='{uid}'")
    g.check(f"d.server.uid == d.clients[a.pid][0].uid == {uid}")
    print("PASS PyTerminal UID", uid, flush=True)


def reboot():
    with patch.object(test_boot, "command", command), DesktopGuest("iso", label="reboot") as g:
        terminal(g, 0)
        g.type("touch /users/root/test\n")
        wait(g, "c.fs.exists('/users/root/test')")
        g.shot("root-terminal")
        g.type("reboot\n")
        boot = g.until(re.compile(rb"pyos:[^\r\n]*\$ $|Fatal Python error"))
        for marker in (
            "Storage synchronized and stopped",
            "PyOS UEFI bootstrap",
            "PyInit userspace PID 1",
            "PyDesktop interactive",
        ):
            g.contains(boot, marker)
        assert g.process.poll() is None
        g.check("not c.fs.exists('/tmp/terminal-uid')")
        terminal(g, 0)
        g.healthy()
        g.type("shutdown\n")
        assert g.process.wait(timeout=30) == 0
        print("PASS reboot to fresh desktop and clean poweroff", flush=True)


def ordinary():
    with DesktopGuest("iso", label="user-terminal") as g:
        terminal(g, 1000)
        g.cmd("runas user python /bin/reboot", "administrator required")
        g.healthy()
        g.power("shutdown")
        print("PASS ordinary user denied reboot", flush=True)


if __name__ == "__main__":
    reboot()
    ordinary()
