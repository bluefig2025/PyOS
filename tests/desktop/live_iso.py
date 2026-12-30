"""Boot the release as an optical disc and a USB stick with no PS/2 devices."""

import re
from guest import DesktopGuest, wait, time


def live(medium):
    with DesktopGuest(medium, label="live-" + medium) as g:
        assert b"PyOS ISO application index loaded" in g.log
        assert b"PyOS application libraries loaded" not in g.log
        if medium == "usb":
            for marker in (
                b"UEFI USB boot",
                b"No PS/2 controller",
                b"USB storage slot=",
                b"USB keyboard slot=",
                b"USB mouse slot=",
            ):
                assert marker in g.log, marker
        g.contains(g.info(), "X.Org DISPLAY=:0")

        def stats():
            line = g.cmd("cat /proc/iso", "ISO9660 APPS.BIN")
            print(line.splitlines()[1], flush=True)
            return [int(x) for x in re.findall(r"\d+", line.split("bytes=")[1])]

        size, used, reserved, hits, io = stats()
        assert 0 < used <= reserved <= 393216 and 0 < io * 65536 < size
        start = g.stats()
        time.sleep(2.4)
        delta = g.stats()["bytes"] - start["bytes"]
        assert delta < 1024 * 768 * 4, delta
        print(medium, "idle updates", delta, "bytes", flush=True)
        g.move(564, 426)
        wait(g, "(d.pointer.x,d.pointer.y)==(564,426)", 10)
        g.key("ctrl", "alt", "t")
        wait(g, "a and a.app=='pyterminal'", 30)
        time.sleep(0.5)
        g.type("touch /tmp/live\n")
        wait(g, "c.fs.exists('/tmp/live')", 10)
        g.shot("live-" + medium)
        g.close()
        wait(g, "not d.windows and not d.clients", 10)
        after = stats()
        assert after[-1] > io
        g.cmd("pysettings")
        wait(g, "a and a.app=='pysettings'")
        g.close()
        wait(g, "not d.windows and not d.clients")
        final = stats()
        assert final[-2] > after[-2] and final[-1] - after[-1] < 150
        g.healthy()
        g.power("shutdown")
        print("PASS", medium, "UEFI, demand reads, X damage, input, cache and shutdown", flush=True)


if __name__ == "__main__":
    live("usb")
    live("iso")
