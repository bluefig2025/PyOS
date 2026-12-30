"""Install from the real X desktop. Boot the resulting disk with no CD attached."""

from common import *
from guest import wait
import re, os, json


def show(g, name):
    start = time.monotonic()
    g.cmd(name)
    key = name.split()[1] if name.startswith("pyadmin ") else name
    wait(g, "a and a.app=='" + key + "'", 60)
    time.sleep(0.65)
    print("WINDOW", key, round(time.monotonic() - start, 2), flush=True)
    assert g.window(key)[:2] == (157, 110) or key == "pyterminal"


def close(g):
    g.close()
    wait(g, "not d.windows")


def inspect_root(path):
    with tempfile.TemporaryDirectory() as work:
        image = pathlib.Path(work) / "disk.ext2"
        with path.open("rb") as src, image.open("wb") as out:
            # Extract the complete GPT root entry, independent of image capacity.
            import struct

            src.seek(512)
            header = src.read(512)
            assert header[:8] == b"EFI PART"
            table, count, stride = struct.unpack_from("<QII", header, 72)
            assert count >= 2 and stride >= 128
            src.seek(table * 512 + stride + 32)
            first, last = struct.unpack("<QQ", src.read(16))
            assert first > 0 and first <= last < path.stat().st_size // 512
            src.seek(first * 512)
            remaining = (last + 1 - first) * 512
            while remaining:
                part = src.read(min(remaining, 1 << 20))
                assert part, "short GPT root"
                out.write(part)
                remaining -= len(part)
        subprocess.run(["sgdisk", "-v", path], check=True)
        subprocess.run(["e2fsck", "-fn", image], check=True)
        for key, expected in (
            ("/home/user/test.txt", b"pyos editor"),
            ("/etc/passwd", b"student:"),
            ("/var/log/journal/current", b"pyinit"),
            ("/opt/bin/nano", b"PyNano"),
        ):
            assert expected in subprocess.check_output(["debugfs", "-R", "cat " + key, image])
        print("PASS independent Linux inspection", flush=True)


def trial(d, graphical=True):
    with d.open("xb") as f:
        f.truncate(1024 << 20)
    disk = [("virtio", d, False)]
    t = time.monotonic()
    if graphical:
        with DesktopGuest("iso", label="live-installer", disks=disk) as g:
            print("LIVE", time.monotonic() - t)
            show(g, "pyadmin pyinstaller /dev/vda")
            g.click(351, 262)
            g.type("/dev/vda")
            shot(g, "installer-confirm")
            t = time.monotonic()
            g.click(500, 293)
            wait(g, "'vda2' in c.fs.disks", 55)
            wait(g, "getattr(c.fs,'install_done',False)", 150)
            time.sleep(1)
            shot(g, "installer-done")
            print("INSTALLED", time.monotonic() - t, flush=True)
            g.healthy()
            g.power("shutdown")
    else:
        with Guest("iso", label="text-install", disks=disk) as g:
            g.cmd("pyinstall /dev/vda --confirm-blank", "Installed PyOS")
            g.power("shutdown")
    t = time.monotonic()
    with DesktopGuest("installed", label="disk-desktop", disks=disk) as g:
        print("INSTALLED DESKTOP", time.monotonic() - t, flush=True)
        assert b"ISO9660 APPS.BIN" not in g.log
        g.contains(g.info(), "X.Org DISPLAY=:0")
        for cmd, marker in (
            ("ps", "PyInit"),
            ("lsblk", "vda2"),
            ("mount", "/dev/vda2 / ext2 rw"),
            ("df -h", "ext2"),
            ("cat /etc/os-release", "26.0"),
            ("cat /proc/1/status", "Pid:\t1"),
            ("pyctl status", "PID 1"),
            ("pyctl list-units", "network.service active"),
            ("pyctl list-dependencies graphical.target", "multi-user.target"),
            ("pyjournal -b", "PID 1 started"),
            ("pyjournal -u network.service", "active"),
            ("pynetworkctl status", ""),
            ("pyresolvectl status", "nameserver"),
            ("pyloginctl list-sessions", "xsession"),
            ("pytimedatectl status", "UTC"),
            ("pypkg update", "Verified signed"),
            ("pypkg search pynano", "editor"),
        ):
            t = time.monotonic()
            result = g.cmd(cmd)
            print(cmd, repr(result[0:90]), round(time.monotonic() - t, 3), flush=True)
            g.contains(result, marker)
        show(g, "pyadmin pyservices")
        old = g.cmd("pyctl show network.service")
        g.click(463, 585)
        time.sleep(0.9)
        current = g.cmd("pyctl show network.service")
        assert re.search(r'"pid": (\d+)', old)[1] != re.search(r'"pid": (\d+)', current)[1], (
            old,
            current,
        )
        shot(g, "services")
        close(g)
        show(g, "pyadmin pypackages")
        g.click(338, 584)
        wait(g, "c.fs.exists('/var/lib/pypkg/db.json')", 20)
        time.sleep(0.8)
        shot(g, "packages")
        close(g)
        g.cmd("pypkg list --installed", "pynano 26.0 installed")
        g.cmd("pypkg verify pynano", "Integrity OK")
        show(g, "pyterminal")
        g.type("nano /home/user/test.txt\n")
        time.sleep(2.5)
        g.type("pyos editor")
        time.sleep(0.5)
        g.key("ctrl", "o")
        time.sleep(0.8)
        shot(g, "pynano")
        g.cmd("cat /home/user/test.txt", "pyos editor")
        g.key("ctrl", "x")
        time.sleep(0.4)
        close(g)
        g.cmd("hostname pyos-test")
        g.cmd("pytimedatectl set-timezone America/Chicago", "America/Chicago")
        g.cmd("useradd student", "uid=1001")
        g.cmd("pyctl enable identity.service", "OK")
        g.cmd(
            "sh -c 'ln /home/user/test.txt /home/user/hard; ln -s test.txt /home/user/sym; chmod 640 /home/user/test.txt'"
        )
        g.cmd("sync", "sync complete")
        g.healthy()
        g.power("shutdown")
    t = time.monotonic()
    with Guest("installed", label="disk-reboot", disks=disk) as g:
        print("REBOOT", time.monotonic() - t)
        for cmd, marker in (
            ("pytimedatectl status", "America/Chicago"),
            ("hostname", "pyos-test"),
            ("cat /etc/passwd", "student:"),
            ("pyctl is-enabled identity.service", "yes"),
            ("pyjournal -b -1 -u pyinit", "shutdown"),
            ('sh -c "nano --version"', "PyNano 26.0"),
            ('sh -c "cat /home/user/sym"', "pyos editor"),
            ('sh -c "stat -c %a /home/user/hard"', "640"),
            ("pypkg verify pynano", "Integrity OK"),
            ("fsck.ext2 /dev/vda2", "Checked"),
        ):
            g.cmd(cmd, marker)
            print("PASS retained", cmd, flush=True)
        g.power("shutdown")
    inspect_root(d)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="pyos-install-") as tmp:
        trial(pathlib.Path(tmp) / "sandbox.img", "--text" not in sys.argv)
