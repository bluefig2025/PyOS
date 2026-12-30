"""Repeated browser and file workloads after a USB RAM boot."""

import os, time, ast
from unittest.mock import patch
from guest import DesktopGuest, wait


def snapshot(g):
    result = g.cmd(
        'kpython -c "from kernel import elf;import pyhal,gc;gc.collect();p=list(elf.running.values());print((len(p),sum(len(x.threads) for x in p),sum(len(x.fds) for x in p),sum(bool(x.renderer) for x in p),pyhal.heap_usage(),pyhal.memory()[2]))"'
    )
    row = ast.literal_eval(result.splitlines()[1])
    print("applications threads descriptors renderers heap physical", row, flush=True)
    return row


with (
    patch.dict(os.environ, PYOS_BOOT_OPTIONS="ramboot=full", NETWORK="0"),
    DesktopGuest("usb", label="live-stress") as g,
):
    g.cmd("pyhardware --storage", '"RAM"')
    g.cmd("pyperf record")
    dma = g.cmd("cat /proc/dma")
    samples = []
    for i in range(5):
        g.cmd("pyfiles")
        wait(g, "a and a.app=='pyfiles'")
        g.cmd("pybrowser")
        wait(g, "a and a.app=='pybrowser' and len(d.windows)==2")
        time.sleep(1.5)
        x, y, w, h = g.window("pybrowser")
        for j in range(3):
            g.drag(x + 100, y + 14, x + 105, y + 18)
            x, y, w, h = g.window("pybrowser")
            g.drag(x + w - 4, y + h - 4, x + w - 10, y + h - 8)
            x, y, w, h = g.window("pybrowser")
        g.close()
        wait(g, "a and a.app=='pyfiles' and len(d.windows)==1")
        g.close()
        wait(g, "not d.windows and not d.clients")
        g.cmd("echo pass%d > /tmp/iteration" % i)
        g.cmd("cat /tmp/iteration", "pass%d" % i)
        time.sleep(1)
        samples.append(snapshot(g))
        assert dma == g.cmd("cat /proc/dma")
        g.healthy()
    for row in samples:
        assert row[3] == 0, samples
    assert samples[-1][:3] == samples[0][:3], samples
    g.cmd("pyperf record")
    g.cmd("pyperf report", "dispatches=")
    g.power("shutdown")
    print("PASS five RAM desktop cycles")
