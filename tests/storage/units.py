from common import *

with tempfile.TemporaryDirectory() as tmp:
    d = pathlib.Path(tmp) / "scratch.img"
    with d.open("xb") as f:
        f.truncate(24 << 20)
    with Guest("iso", label="units", disks=[("virtio", d, False)]) as g:

        def check(cmd, marker=None):
            out = g.cmd(cmd)
            print(out, flush=True)
            if marker:
                g.contains(out, marker)

        check("pyctl start version.socket", "OK")
        check(
            "runas root python3 -c \"import socket;s=socket.socket(1);s.settimeout(5);s.connect('/run/pyinit/services/version');print(s.recv(256))\"",
            "VERSION_ID=26.0",
        )
        check("pyctl stop version.socket", "OK")
        check("pyctl start version.path", "OK")
        check("touch /run/pyinit/show-version")
        time.sleep(0.6)
        check("pyctl show identity.service", '"exit": 0')
        check("pyctl start virtio.device", "OK")
        check("mkfs.ext2 /dev/vda --confirm-blank", "ext2 UUID=")
        check("mkfs.ext2 /dev/vda --confirm-blank", "nonblank")
        check("mkdir /mnt/test")
        check(
            "runas root sh -c 'printf \"[Mount]\\nWhat=/dev/vda\\nWhere=/mnt/test\\nType=ext2\\nOptions=rw,sync\\n\" > /etc/pyinit/system/test.mount'"
        )
        check("pyctl daemon-reload", "reloaded")
        check("pyctl start test.mount", "OK")
        check("mount", "/mnt/test ext2 rw")
        check("echo persistent > /mnt/test/message")
        check("pyctl stop test.mount", "OK")
        check("mount -r /dev/vda /mnt/test")
        check("cat /mnt/test/message", "persistent")
        check("umount /mnt/test")
        g.power("pyctl poweroff")
    subprocess.run(["e2fsck", "-fn", d], check=True)
