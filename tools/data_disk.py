"""Create a new regular raw image, never overwrite an existing destination."""

import argparse
import pathlib
import subprocess
import tempfile
import shutil
import os


def run(*args):
    subprocess.run([str(v) for v in args], check=True, stdout=subprocess.DEVNULL)


def create(path, layout="gpt", size=80, fixtures=False):
    path = pathlib.Path(path)
    if path.suffix != ".img" or not 68 <= size <= 1024:
        raise ValueError("use a new .img and 68..1024 MiB")
    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists() or path.is_symlink():
        raise FileExistsError(path)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        root = pathlib.Path(tmp)
        disk = root / "disk.img"
        with disk.open("xb") as f:
            f.truncate(size << 20)
        start = 0 if layout in ("volume", "malformed") else 2048
        sectors = size * 2048 - start - (2048 if start else 0)
        if layout == "gpt":
            run(
                "sgdisk",
                "--clear",
                "--new=1:2048:" + str(start + sectors - 1),
                "--typecode=1:0700",
                "--change-name=1:PyOS data",
                disk,
            )
        elif layout == "mbr":
            with disk.open("r+b") as f:
                f.seek(446)
                f.write(
                    bytes([0, 0, 2, 0, 12, 254, 255, 255])
                    + start.to_bytes(4, "little")
                    + sectors.to_bytes(4, "little")
                )
                f.seek(510)
                f.write(b"\x55\xaa")
        if layout != "blank":
            vol = root / "fat.img"
            with vol.open("xb") as f:
                f.truncate(sectors * 512)
            run("mkfs.fat", "-F", "32", "-s", "1", "-n", "PYOSDATA", "-h", start, vol)
            run("mmd", "-i", vol, "::/user")

            def copy(name, data):
                src = root / "src"
                src.write_bytes(data)
                run("mcopy", "-i", vol, src, "::/" + name)

            copy("PYOS.CFG", b"PYOS-DATA-1\nmount=/home\n")
            if fixtures:
                copy("user/Host long filename.txt", b"created on host\n")
                copy("user/fragment.bin", b"A" * 512)
                copy("user/guard.bin", b"G" * 2048)
                # Extend the first file around guard.bin using standard mtools allocation.
                with vol.open("r+b") as f:
                    boot = f.read(512)
                    fat = int.from_bytes(boot[14:16], "little") * 512
                    width = int.from_bytes(boot[36:40], "little") * 512
                    data = fat + width * 2
                    f.seek(data + 512)
                    directory = f.read(512)
                    i = directory.index(b"FRAGMENTBIN")
                    first = int.from_bytes(directory[i + 26 : i + 28], "little")
                    extra = first + 16
                    for offset in (fat, fat + width):
                        f.seek(offset + extra * 4)
                        assert f.read(4) == bytes(4)
                        f.seek(offset + first * 4)
                        f.write(extra.to_bytes(4, "little"))
                        f.seek(offset + extra * 4)
                        f.write((0xFFFFFFF).to_bytes(4, "little"))
                    f.seek(data + (extra - 2) * 512)
                    f.write(b"B" * 512)
                    f.seek(data + 512 + i + 28)
                    f.write((1024).to_bytes(4, "little"))
                    f.seek(512 + 488)
                    free = int.from_bytes(f.read(4), "little")
                    f.seek(512 + 488)
                    f.write((free - 1).to_bytes(4, "little"))
            if layout == "malformed":
                with vol.open("r+b") as f:
                    f.seek(13)
                    f.write(b"\x03")
            with disk.open("r+b") as f, vol.open("rb") as src:
                f.seek(start * 512)
                shutil.copyfileobj(src, f)
        os.link(disk, path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("image", nargs="?", default="data/home.img")
    parser.add_argument(
        "--layout", choices=["gpt", "mbr", "volume", "blank", "malformed"], default="gpt"
    )
    parser.add_argument("--disk-size", type=int, default=80)
    parser.add_argument("--fixtures", action="store_true")
    opts = parser.parse_args()
    print(create(opts.image, opts.layout, opts.disk_size, opts.fixtures))
