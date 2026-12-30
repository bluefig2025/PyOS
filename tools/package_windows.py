"""Optional, explicitly requested runtime export. The normal build only creates an ISO."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import argparse
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="new .zip outside dist and data")
    target = parser.parse_args().archive.resolve()
    root = Path(__file__).resolve().parents[1]
    dist = Path(os.environ.get("DIST_DIR", "dist")).resolve()
    if (
        target.suffix != ".zip"
        or target.is_relative_to(dist)
        or target.is_relative_to(root / "data")
    ):
        parser.error("choose a new .zip outside dist and data")
    name = "PyOS-" + (root / "VERSION").read_text().strip() + "-x86_64.iso"
    if not (dist / name).is_file():
        parser.error("build the ISO first")
    with ZipFile(target, "x", ZIP_DEFLATED, compresslevel=1) as z:
        for f in (
            "Launch-PyOS.bat",
            "VERSION",
            "tools/New-PyOSHome.ps1",
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
            "README.md",
        ):
            z.write(root / f, f)
        z.write(dist / name, "dist/" + name)


if __name__ == "__main__":
    main()
