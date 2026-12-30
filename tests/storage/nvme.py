from guest_storage import inline, Guest
from pathlib import Path
import tempfile, os
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "scratch.img"
    with path.open("xb") as f:
        f.truncate(32 << 20)
        f.seek(4096)
        f.write(b"NVME_TEST")
    for mode in ("nvme", "nvme_test", "nvme"):
        with (
            patch.dict(os.environ, PYOS_BOOT_OPTIONS=mode),
            Guest("iso", label="nvme-" + mode, disks=[("nvme", path, False)]) as g,
        ):
            g.cmd("cat /proc/partitions", "nvme0n1")
            base = "d=f.disks['nvme0n1']; "
            inline(g, base + "print(d.read_blocks(8)[:9])", "NVME_TEST")
            if mode == "nvme":
                inline(g, base + "d.write_blocks(16,bytes(512))", "read-only disk")
            else:
                inline(
                    g,
                    base
                    + "d.write_blocks(16,b'Z'*65536); d.flush(); d.invalidate(); print(d.read_blocks(16,128)==b'Z'*65536)",
                    "True",
                )
            inline(g, base + "d.read_blocks(d.count)", "block bounds")
            g.power("shutdown")
        print("PASS", mode, flush=True)
    with path.open("rb") as f:
        f.seek(8192)
        assert f.read(65536) == b"Z" * 65536
