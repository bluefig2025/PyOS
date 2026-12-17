"""Create the Windows release asset from an existing verified PyOS disk."""

from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def digest(path):
    result = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def main():
    version = (ROOT / "VERSION").read_text().strip()
    disk = DIST / f"PyOS-{version}-x86_64.img"
    expected = (DIST / "SHA256SUMS").read_text().splitlines()
    checksum = f"{digest(disk)}  {disk.name}"
    if checksum not in expected:
        raise SystemExit(f"Disk does not match dist/SHA256SUMS: {disk.name}")

    template = DIST / f"PyOS-{version}-data.img"
    data_hash = f"{digest(template)}  {template.name}"
    if data_hash not in expected:
        raise SystemExit("Data template checksum mismatch")
    files = [
        template,
        ROOT / "VERSION",
        ROOT / "LICENSE",
        disk,
        DIST / "LICENSE",
        DIST / "THIRD_PARTY_NOTICES.md",
        DIST / "BUILD-INFO.txt",
    ]
    for name in (
        "PYOS-LICENSE",
        "CPYTHON-LICENSE",
        "CPYTHON-COMPONENTS",
        "MUSL-COPYRIGHT",
        "GNU-EFI-COPYRIGHT",
        "GCC-RUNTIME-COPYRIGHT",
        "DEJAVU",
        "FONT8X8-NOTICE",
    ):
        files.append(DIST / "licenses" / (name + ".txt"))
    for path in files:
        if not path.is_file():
            raise SystemExit(f"Missing release file: {path}")

    launcher = ROOT / "Launch-PyOS.bat"
    batch = launcher.read_text(encoding="ascii").replace("\n", "\r\n")
    archive = DIST / f"PyOS-{version}-Windows-x86_64.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as package:
        for path in files:
            package.write(path, path.relative_to(ROOT).as_posix())
        package.writestr(launcher.name, batch)
        package.writestr("dist/SHA256SUMS", checksum + "\n" + data_hash + "\n")
        package.writestr(
            "START-HERE.txt",
            (
                f"PyOS {version} for QEMU on Windows\r\n\r\n"
                "1. Install QEMU for Windows from https://www.qemu.org/download/#windows\r\n"
                "   Include the x86-64 emulator, SDL and EDK2 firmware.\r\n"
                "2. Extract this entire ZIP, then double-click Launch-PyOS.bat.\r\n"
                "3. Click PyOS to open apps. Press Ctrl+Alt+G to release the mouse.\r\n"
                "4. Run Launch-PyOS.bat --create-data once to create data\\home.img.\r\n"
                "   Future launches reuse it for /home. Never edit the disk under dist.\r\n"
                "5. Use the power menu > Shut down to flush changes. Other RAM files are lost.\r\n\r\n"
                "Two CPUs are enabled by default. Use Launch-PyOS.bat --cpus 4 for four.\r\n"
                "For software emulation, run Launch-PyOS.bat --tcg in Command Prompt.\r\n"
                "For wide mode, run Launch-PyOS.bat --resolution 1280x800.\r\n"
                "The disk image and its license notices are under dist.\r\n"
            ),
        )
    manifest = archive.with_suffix(".zip.sha256")
    manifest.write_text(f"{digest(archive)}  {archive.name}\n", encoding="ascii", newline="\n")
    print(archive, archive.stat().st_size, "bytes")
    print(manifest.read_text().strip())


if __name__ == "__main__":
    main()
