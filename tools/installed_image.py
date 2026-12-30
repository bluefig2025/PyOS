"""Use the actual PyOS installer on a new virtual disk. No host block devices."""

import hashlib, sys, os, tempfile, shutil, subprocess, time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tests/boot"))
os.environ.setdefault("BOOT_TIMEOUT", "240")
from test_boot import Guest


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    dist = root / "build" / "test-images"
    dist.mkdir(parents=True, exist_ok=True)
    target = dist / f"PyOS-{Guest.version}-installed.img"
    manifest = dist / "SHA256SUMS"
    records = manifest.read_text().splitlines() if manifest.is_file() else []
    if (
        target.is_symlink()
        or target.exists()
        and digest(target) + "  " + target.name not in records
    ):
        raise ValueError("refusing to replace unverified installed disk")
    with tempfile.TemporaryDirectory(dir=root / "build", prefix="install-") as tmp:
        path = Path(tmp) / "system.img"
        with path.open("xb") as f:
            f.truncate(1024 << 20)
        disks = [("virtio", path, False)]
        with Guest("iso", label="installer", disks=disks) as guest:
            t = time.monotonic()
            print(guest.cmd("pyinstall /dev/vda --confirm-blank", "Installed PyOS"))
            print("Installation seconds", time.monotonic() - t)
            guest.power("shutdown")
        subprocess.run(["sgdisk", "-v", path], check=True)
        clone = Path(tmp) / "clone.img"
        shutil.copyfile(path, clone)
        with Guest("installed", label="installed-check", disks=[("virtio", clone, False)]) as guest:
            guest.cmd("mount", "/dev/vda2 / ext2 rw")
            guest.cmd("pyctl status", "network.service active")
            guest.cmd("cat /proc/1/status", "Pid:\t1")
            guest.cmd("fsck.ext2 /dev/vda2", "Checked")
            guest.power("shutdown")
        record = digest(path) + "  " + target.name
        print(record)
        path.replace(target)
        manifest.write_text(
            "\n".join(
                [line for line in records if not line.endswith("  " + target.name)] + [record]
            )
            + "\n"
        )


if __name__ == "__main__":
    main()
