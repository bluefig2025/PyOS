from guest_storage import inline, Guest
from pathlib import Path
import tempfile, os, test_boot
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "sd.img"
    with path.open("xb") as f:
        f.truncate(64 << 20)
        f.seek(4096)
        f.write(b"TEST_CARD")
    original = test_boot.command

    def attach(*args, **kw):
        return original(*args, **kw) + [
            "-drive",
            f"if=none,id=card,format=raw,file={path}",
            "-device",
            "sdhci-pci",
            "-device",
            "sd-card,drive=card",
        ]

    with (
        patch.dict(os.environ, PYOS_BOOT_OPTIONS="sdcard"),
        patch.object(test_boot, "command", attach),
        Guest("iso", label="sdcard") as g,
    ):
        g.cmd("cat /proc/partitions", "mmcblk0 131072")
        inline(g, "d=f.disks['mmcblk0']; print(d.read_blocks(8,2)[:9])", "TEST_CARD")
        inline(g, "f.disks['mmcblk0'].write_blocks(8,bytes(512))", "read-only disk")
        g.power("shutdown")
    with path.open("rb") as f:
        f.seek(4096)
        assert f.read(9) == b"TEST_CARD"
    print("PASS SDHCI read and write refusal")
