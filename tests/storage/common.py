import pathlib, sys, subprocess, tempfile, time, shutil

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests/desktop"), str(ROOT / "tests/boot")]
from guest import DesktopGuest
from test_boot import Guest
from tools.data_disk import create


def inspect(disk, offset=1, files=None):
    with tempfile.TemporaryDirectory() as tmp:
        image = pathlib.Path(tmp) / "verify.fat"
        with disk.open("rb") as f, image.open("wb") as out:
            f.seek(offset << 20)
            n = int.from_bytes(f.read(512)[32:36], "little")
            assert 65525 < n <= disk.stat().st_size // 512
            f.seek(offset << 20)
            while n:
                length = min(n, 2048)
                data = f.read(length * 512)
                assert len(data) == length * 512
                out.write(data)
                n -= length
        subprocess.run(["fsck.fat", "-n", image], check=True)
        for path, data in (files or {}).items():
            out = subprocess.check_output(["mtype", "-i", image, "::/" + path])
            assert out == data, (path, len(out), out[:50])
            print("mtype verified", path, len(out), "bytes", flush=True)


def shot(g, name):
    g.shot(name)
    p = ROOT / "build" / ("desktop-" + name + ".ppm")
    subprocess.run(["python3", "tools/ppm-to-png.py", p], check=True)
    dest = ROOT / "build/screenshots"
    dest.mkdir(exist_ok=True)
    shutil.copyfile(p.with_suffix(".png"), dest / p.with_suffix(".png").name)
