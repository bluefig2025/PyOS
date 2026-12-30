"""Timed optical boot and input-to-observed-state probes, using disposable guests."""

import os, time, json, re, statistics
from pathlib import Path
from guest import DesktopGuest, wait

now = time.monotonic


def run():
    data = dict(accel=os.getenv("ACCEL", "auto"))
    started = now()
    with DesktopGuest("iso", label="bench") as g:
        data["desktop_s"] = now() - started

        def cpu():
            s = Path(f"/proc/{g.process.pid}/stat").read_text().split()
            return (int(s[13]) + int(s[14])) / os.sysconf("SC_CLK_TCK")

        def idle(label):
            s = g.stats()
            start = now()
            t = cpu()
            time.sleep(4)
            data[label + "_cpu_pct"] = 100 * (cpu() - t) / (now() - start)
            after = g.stats()
            data[label + "_heap"] = after["heap"]
            data[label + "_bytes"] = after["bytes"] - s["bytes"]

        idle("idle")
        for name in ("pyfiles", "pyedit", "pyterminal", "pybrowser"):
            start = now()
            g.cmd(name)
            wait(g, f"a and a.app=='{name}'", 100)
            data[name + "_s"] = now() - start
            if name == "pyterminal":
                time.sleep(0.7)
                g.type("touch /tmp/t")
                start = now()
                g.key("ret")
                wait(g, "c.fs.exists('/tmp/t')")
                data["enter_observed_ms"] = 1000 * (now() - start)
                x, y, w, h = g.window(name)
                for mode, px, py in (("drag", x + 88, y + 13), ("resize", x + w - 4, y + h - 4)):
                    g.move(px, py)
                    g.press(True)
                    before = g.stats()
                    start = now()
                    for i in range(20):
                        g.move(px + 5 * i, py + 2 * i, 0.035)
                    g.press(False)
                    time.sleep(0.3)
                    after = g.stats()
                    data[mode + "_presents_per_s"] = (after["presents"] - before["presents"]) / (
                        now() - start
                    )
                    data[mode + "_bytes"] = after["bytes"] - before["bytes"]
                    x, y, w, h = g.window(name)
            if name == "pybrowser":
                idle("browser")
            g.close()
            wait(g, "not d.windows", 50)
        data["archive"] = g.cmd("cat /proc/iso").strip()[:240]
        g.healthy()
        g.power("shutdown")
    print(json.dumps(data), flush=True)


if __name__ == "__main__":
    run()
