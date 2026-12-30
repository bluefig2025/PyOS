from common import *
from guest import wait

source = "print('Persistent PyOS')\nprint(7*6)\n"


def run(path, stage):
    with DesktopGuest(disks=[("virtio", path, False)], label="persist-" + str(stage)) as g:
        g.cmd("mount", "/home fat32 rw")
        if stage == 1:
            g.cmd("pyedit")
            g.window("pyedit")
            g.type(source)
            g.key("ctrl", "s")
            g.type("persist.py\n")
            g.check("a.path=='/home/user/persist.py' and not a.modified")
            g.cmd("umount /home", "mount busy")
            shot(g, "saved-script")
            g.close()
        else:
            g.check("d.settings[0]==1 and d.settings[2]==1")
            g.cmd("hostname", "savedhost")
            g.cmd("cat /home/user/persist.py", "print('Persistent PyOS')")
        g.cmd("pyfiles")
        x, y, w, h = g.window("pyfiles")
        for target in ["home", "user", "persist.py"]:
            idx = int(
                g.cmd(
                    "kpython -c \"from kernel.main import context as c; print(c.desktop.active().names.index('"
                    + target
                    + "'))\""
                ).splitlines()[1]
            )
            g.click(x + 232, y + 140 + 30 * idx, 2)
        g.window("pyedit")
        g.check("a.area.text==c.fs.read('/home/user/persist.py')")
        g.close()
        if stage == 2:
            shot(g, "persistent-files")
        g.close()
        g.cmd("pyterminal")
        g.type("python /home/user/persist.py\n")
        wait(g, "a and 'Persistent PyOS' in a.output and '42' in a.output", 10)
        if stage == 1:
            g.type("hostname savedhost\n")
            g.cmd("pysettings")
            x, y, w, h = g.window("pysettings")
            g.click(x + 490, y + 201)
            g.click(x + 355, y + 116)
            g.check("d.settings[0]==1 and d.settings[2]==1")
            g.move(940, 632)
            shot(g, "persistence-boot1")
        else:
            g.type("lsblk\n")
            g.check("'/home' in a.output")
            g.move(945, 630)
            shot(g, "persistence-boot2")
            g.close()
            g.cmd("pydisk")
            x, y, w, h = g.window("pydisk")
            g.check("a.items[a.index].mount=='/home'")
            g.move(921, 635)
            shot(g, "disk")
            g.click(x + 65, y + 143)
            g.check("a.index==0")
            g.close()
            g.cmd("pytop")
            g.move(921, 635)
            shot(g, "hardware")
            g.close()
            from guest_storage import inline

            start = g.stats()
            for i in range(16):
                g.move(500 + i * 15, 460 + i * 5, 0.018)
                inline(
                    g,
                    "f.write('/home/user/scratch','x'*4096); print(len(f.read('/home/user/scratch')))",
                    "4096",
                )
            end = g.stats()
            delta = {k: end[k] - start[k] for k in ("frames", "ticks", "events", "drops", "errors")}
            print("16 pointer movements with 4 KiB FAT write/read pairs", delta)
            assert delta["frames"] >= 8 and not delta["drops"] and not delta["errors"]
            g.cmd("rm /home/user/scratch")
            g.cmd("pydisk")
            x, y, w, h = g.window("pydisk")
            g.click(x + w - 100, y + h - 34)
            g.check("not a.items[a.index].mount")
            g.click(x + w - 100, y + h - 34)
            g.check("c.fs.mounts[a.items[a.index].mount].ro")
            g.cmd("mount", "fat32 ro")
        g.healthy()
        g.power("shutdown")
        print("PASS persistence boot", stage, g.checks, "checks", flush=True)


with tempfile.TemporaryDirectory() as tmp:
    image = create(pathlib.Path(tmp) / "home.img")
    for stage in [1, 2]:
        run(image, stage)
        inspect(
            image,
            files={
                "user/persist.py": source.encode(),
                "desktop.conf": b"1 0 1 0 0 0 1",
                "hostname": b"savedhost\n",
            },
        )
