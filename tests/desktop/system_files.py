"""Exercise the same system files through PyShell, native processes and Qt on X."""

from guest import DesktopGuest, ROOT, time, wait


with DesktopGuest("iso", label="system-files") as g:
    g.cmd("ls /usr/src/pyos/kernel", "systemfs.py")
    g.cmd("ls -l /etc", "-r--r--r--")
    # Compare the guest view with this ISO, even after make clean.
    import os, subprocess, tempfile
    from pathlib import Path

    iso = Path(os.getenv("DIST_DIR") or ROOT / "dist") / "PyOS-26.0-x86_64.iso"
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "BUILD.TXT"
        subprocess.run(
            ["xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/BUILD.TXT", out], check=True
        )
        release = out.read_text()
    g.cmd("cat /proc/build", release)
    assert "BUILD_ID=" in release and "VERSION_ID=26.0" in release
    g.cmd("cat /etc/os-release", release)
    g.cmd("cat /proc/mounts", "systemfs /usr systemfs ro 0 0")
    g.cmd("sh -c 'cat /sys/devices/system/cpu/online; ls /usr/bin'", "python3")
    g.cmd("sh -c 'ls /root'", "Permission denied")
    g.cmd("sh -c 'ls /users/root'", "Permission denied")
    g.cmd("sh -c 'echo nope >/etc/os-release'", "Read-only file system")
    g.cmd("sh -c 'cat /bin/sh/../sh'", "Not a directory")

    def check(code):
        g.cmd('python3 -c "import os;' + code + ';print(21*21)"', "\n441\n")

    check("assert os.listdir('/bin')==os.listdir('/usr/bin');assert os.statvfs('/usr').f_flag & 1")
    check(
        "assert os.readlink('/proc/self/cwd')==os.getcwd();assert os.path.samefile('/proc/self/exe',os.readlink('/proc/self/exe'))"
    )
    check(
        "assert str(os.getpid()) in open('/proc/self/status').read();assert b'-c' in open('/proc/self/cmdline','rb').read()"
    )
    check(
        "f=open('/usr/bin/sh','rb');assert os.pread(f.fileno(),4,0)==bytes.fromhex('7f454c46');assert os.readlink('/proc/self/fd/'+str(f.fileno()))=='/bin/sh'"
    )
    check(
        "assert open('/etc/mtab').read()==open('/proc/mounts').read();assert os.access('/usr/bin/sh',1) and not os.access('/etc/os-release',1)"
    )
    check(
        "assert not os.access('/usr/src/pyos/kernel/main.py',2);assert not os.access('/root/../etc',4)"
    )
    print("PASS native modes, traversal, procfs links, partial reads and mount flags", flush=True)
    g.cmd("pyfiles")
    wait(g, "a and a.app=='pyfiles'")
    g.move(884, 570)
    time.sleep(0.6)

    def table(name):
        # Ignore the live panel and focus highlight in the first cell.
        data = g.shot(name)
        return b"".join(data[(y * 1024 + 340) * 3 : (y * 1024 + 800) * 3] for y in range(222, 480))

    def rendered(name, expected, equal=True):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            frame = table(name)
            if (frame == expected) == equal:
                return frame
            time.sleep(0.15)
        raise AssertionError(name + " listing failed to update")

    def visit(path):
        g.key("ctrl", "l")
        g.type(path + "\n")
        time.sleep(0.65)

    root = table("pyfiles-root")
    visit("/usr/src/pyos/kernel")
    kernel = rendered("pyfiles", root, False)
    g.key("ctrl", "bracket_left")
    rendered("pyfiles-back", root)
    g.key("ctrl", "bracket_right")
    rendered("pyfiles-forward", kernel)
    g.key("ctrl", "l")
    g.type("main.py\n")
    wait(g, "a and a.app=='pyedit'")
    g.check("b'/usr/src/pyos/kernel/main.py' in d.clients[a.pid][0].cmdline")
    g.close()
    wait(g, "a and a.app=='pyfiles'")
    g.key("ctrl", "h")
    g.key("f5")
    visit("/usr/bin")
    visit("/lib")
    visit("/proc")
    visit("/etc/os-release")
    wait(g, "a and a.app=='pyedit'")
    time.sleep(0.6)
    g.type("ignore")
    g.check("not d.clients[a.pid][0].xservice.modified")
    g.shot("pyfiles-release")
    g.key("ctrl", "o")
    g.key("ctrl", "a")
    g.type("/home/user/release.txt")
    g.key("ctrl", "s")
    wait(g, "c.fs.exists('/home/user/release.txt')")
    g.check("c.fs.read('/home/user/release.txt') == c.fs.read('/etc/os-release')")
    g.close()
    wait(g, "a and a.app=='pyfiles'")
    g.close()
    wait(g, "not d.windows and not d.clients")
    g.healthy()
    g.power("shutdown")
    print("PASS X browser, protected editor and writable home copy", flush=True)
