from guest import DesktopGuest, time, wait

for medium, accel, mode in [
    ("iso", None, "1024x768"),
    ("iso", None, "800x600"),
    ("iso", None, "1280x720"),
    ("iso", None, "1280x800"),
    ("iso", None, "1920x1080"),
    ("iso", "tcg", "1024x768"),
]:
    with DesktopGuest(medium, accel, mode, "desktop-" + medium + "-" + (accel or mode),legacy=True) as g:
        g.move(80, 65)
        g.contains(g.info(), "cursor=80,65")
        g.cmd("pyterminal")
        wait(g, "a and (not d.qt or a.frames > 0)", timeout=90)
        g.type("version\n")
        wait(g, f"all(word in (a.session.output if d.qt else a.output) for word in ('PyOS {g.version}', 'version'))")
        g.key("alt", "f4")
        time.sleep(0.2)
        assert g.stats()["windows"] == 0
        g.press(True, "middle")
        assert g.stats()["buttons"] == 4
        g.press(False, "middle")
        assert g.healthy()["buttons"] == 0
        g.power("shutdown")
        print("PASS", medium, accel or "auto", mode, flush=True)
