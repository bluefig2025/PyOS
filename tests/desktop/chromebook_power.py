"""Test the panel and Settings with an injected battery reading in QEMU."""
import time
from guest import DesktopGuest, wait
from qt_desktop import capture


with DesktopGuest(label="chromebook-power") as g:
    g.cmd("pyhardware --battery --wifi", "No Chrome EC detected")
    g.cmd('kpython -c "from kernel.main import context as c; '
          'from drivers.chrome_battery import decode; '
          'c.hw.battery.cache=decode(11,11900,1200,3750,5300,5000,124)"')
    g.cmd("cat /proc/battery", '"capacity": 75')
    wait(g, "d.show_battery")
    g.click(866, 20)
    wait(g, "a and a.app=='pysettings'")
    time.sleep(1)
    capture(g, "battery-simulated")
    g.healthy()
    g.power("shutdown")
    print("PASS X11 panel and Settings with simulated battery")
