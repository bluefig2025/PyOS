# Launch every system tool through the X desktop on a disposable guest.
import tempfile, pathlib
from guest import DesktopGuest, wait, time

with tempfile.TemporaryDirectory(prefix="pyos-tools-") as work:
    d = pathlib.Path(work) / "gui.img"
    with d.open("xb") as f:
        f.truncate(1024 << 20)
    with DesktopGuest("iso", label="tools", disks=[("virtio", d, False)]) as g:
        for (
            name
        ) in "pyservices pylogs pypackages pydisks pynetwork pymonitor pyusers pyarchive pyimage pyinstaller".split():
            print(
                name,
                g.cmd(
                    (
                        "pyadmin "
                        if name in ("pyservices", "pypackages", "pyusers", "pyinstaller")
                        else ""
                    )
                    + name
                    + (" /dev/vda" if name == "pyinstaller" else "")
                ),
            )
            wait(g, "a and a.app=='" + name + "'", 45)
            time.sleep(0.65)
            print(g.window(name))
            g.shot("test-" + name)
            if name == "pyarchive":
                g.click(811, 555)
                wait(g, "c.fs.exists('/home/user/documents.zip')")
                g.click(803, 585)
                wait(g, "c.fs.exists('/home/user/extracted/os-release')")
                g.check(
                    "c.fs.readbytes('/home/user/extracted/os-release')==c.fs.readbytes('/etc/os-release')"
                )
                g.shot("archive-roundtrip")
            g.close()
            wait(g, "not d.windows")
        g.healthy()
        g.power("shutdown")
