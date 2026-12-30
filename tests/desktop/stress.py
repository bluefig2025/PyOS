"""Interactive stress on an actual Q35 guest. All frame times come from PIT."""

from guest import DesktopGuest, time, wait
import os


def main():
    with DesktopGuest(label="stress") as g:

        def sample():
            g.cmd('kpython -c "import gc; gc.collect()"')
            return g.healthy()

        def native_usage():
            return int(g.cmd('kpython -c "import pyhal; print(pyhal.memory()[2])"').splitlines()[1])

        native_start = native_usage()
        initial = sample()
        print("initial", initial, flush=True)
        for n in range(12):
            g.cmd(("pyterminal", "pyfiles", "pyedit", "pysettings", "pytop", "about")[n % 6])
            time.sleep(0.075)
            assert g.stats()["windows"] == 1
            g.close()
            assert g.stats()["graphics"] == initial["graphics"]
        for name in ("pyedit", "pyterminal", "pyfiles", "pycalculator"):
            g.cmd(name)
        time.sleep(0.1)
        assert g.stats()["windows"] == 4
        for _ in range(4):
            g.close()
        g.cmd("pyterminal")
        x, y, w, h = g.window("pyterminal")
        g.move(x + 110, y + 18)
        g.press(True)
        start = g.stats()
        for i in range(200):
            n = i % 40
            g.move(x + 110 + 5 * (n if n < 20 else 40 - n), y + 18 + (i % 20) * 2, 0.015)
        g.press(False)
        end = g.healthy()
        print("drag start", start, "drag end", end, flush=True)
        print(
            "guest drag: %.2f FPS"
            % (1000 * (end["frames"] - start["frames"]) / (end["ticks"] - start["ticks"])),
            flush=True,
        )
        for i in range(8):
            x, y, w, h = g.window("pyterminal")
            dx = -31 if i % 2 == 0 else 31
            g.drag(x + w - 8, y + h - 8, x + w - 8 + dx, y + h - 8 + dx)
            assert g.window("pyterminal")[2:] == (w + dx, h + dx)
        for j in range(24):
            events = []
            for i in range(6):
                events.extend(
                    dict(type="key", data={"down": down, "key": dict(type="qcode", data="a")})
                    for down in (True, False)
                )
            g.event(events, 0.018)
            g.move(460 + j * 10, 351, 0.005)
        wait(g, "a.line.text=='a'*144", 5)
        g.close()
        g.cmd(
            "kpython -c \"from pyos import filesystem as f; f.write('/tmp/large', ('abcdef'+chr(10))*6000)\""
        )
        g.cmd(
            "kpython -c \"from kernel.main import context as c; c.desktop.launch('pyedit','/tmp/large')\""
        )
        g.type("edited")
        g.key("ctrl", "s")
        time.sleep(0.2)
        g.check("c.fs.read('/tmp/large').startswith('edited') and len(a.area.text)==42006")
        g.close()
        g.cmd("pysettings")
        x, y, w, h = g.window("pysettings")
        for j in range(8):
            g.click(x + 260 + 220 * (j % 2), y + 202)
            assert g.stats()["theme"] == j % 2
        g.close()
        for j in range(5):
            g.restart()
            assert g.stats()["graphics"] == initial["graphics"]
        for i in range(400):
            g.move(500 + i % 13 * 7, 410 + i % 19 * 4, 0.003)
        time.sleep(0.25)
        before = sample()
        print("before idle", before, flush=True)
        duration = int(os.environ.get("IDLE_SECONDS", "60"))
        start = time.monotonic()
        time.sleep(duration)
        end = sample()
        print("idle host seconds", round(time.monotonic() - start, 2), "final", end, flush=True)
        assert end["ticks"] > before["ticks"]
        assert end["frames"] - before["frames"] <= duration + 3
        assert end["graphics"] == initial["graphics"] and end["heap"] < initial["heap"] + 500000
        native_end = native_usage()
        print("Native allocator bytes before and after", native_start, native_end)
        assert native_end == native_start
        g.power("shutdown")
        print("PASS stress and idle")


if __name__ == "__main__":
    main()
