from guest import DesktopGuest, time

for medium, accel, mode in [
    ("iso", None, "1024x768"),
    ("img", None, "800x600"),
    ("img", None, "1280x720"),
    ("img", None, "1280x800"),
    ("img", None, "1920x1080"),
    ("img", "tcg", "1024x768"),
]:
    with DesktopGuest(medium, accel, mode, "desktop-" + medium + "-" + (accel or mode)) as g:
        g.move(80, 65)
        g.contains(g.info(), "cursor=80,65")
        g.cmd("pyterminal")
        time.sleep(0.25)
        g.type("version\n")
        g.check(f"'PyOS {g.version}' in a.output and 'version' in a.output")
        g.key("alt", "f4")
        time.sleep(0.2)
        assert g.stats()["windows"] == 0
        g.press(True, "middle")
        assert g.stats()["buttons"] == 4
        g.press(False, "middle")
        assert g.healthy()["buttons"] == 0
        g.power("shutdown")
        print("PASS", medium, accel or "auto", mode, flush=True)
