"""Non-destructive profile-aware checks against the published ISO."""

import os
from test_boot import Guest

profile = os.getenv("PROFILE", "full")
with Guest("iso", label="smoke-" + profile, graphical=True) as g:
    g.cmd("cat /proc/build", "PYOS_PROFILE=" + profile)
    assert b"recovery:" not in g.log and b"Traceback" not in g.log
    g.cmd("pyhardware --save /tmp/hw.json")
    g.cmd("cat /tmp/hw.json", "memory_map_entries")
    g.cmd("pyhardware --json", '"firmware"')
    for sub, token in zip(
        "top record report boot scheduler io interrupts memory processes".split(),
        (
            "USER_TICKS",
            "Recorded",
            "dispatches",
            "PCI scan_ms",
            "overdue",
            "cache",
            "vector",
            "GC runs",
            "PREEMPT",
        ),
    ):
        g.cmd("pyperf " + sub, token)
    if profile in ("full", "desktop"):
        g.cmd("pyperf graphics", "X.Org DISPLAY=:0")
    else:
        g.cmd("desktop-info", "desktop inactive")
    if profile != "minimal":
        g.cmd("pyctl status", "network.service")
        g.cmd("sh -c 'pyperf scheduler'", "dispatches=")
        g.cmd("sh -c 'pyhardware --pci'", '"address"')
        files = g.cmd("ls /bin")
        assert ("pybrowser" in files) == (profile == "full")
    g.power("shutdown")
    print("PASS", profile, g.checks)
