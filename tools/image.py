"""Construct GPT/FAT ESP disk and El Torito UEFI ISO, using ordinary files."""

import hashlib
import pathlib
import shutil
import subprocess
import tempfile
import platform

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(*args):
    subprocess.run([str(a) for a in args], check=True, stdout=subprocess.DEVNULL)


def main():
    for tool in ("mkfs.fat", "mmd", "mcopy", "sgdisk", "xorriso"):
        if not shutil.which(tool):
            raise SystemExit("missing " + tool + "; run make deps")
    version = (ROOT / "VERSION").read_text().strip()
    dist, build = ROOT / "dist", ROOT / "build"
    dist.mkdir(exist_ok=True)
    base = "PyOS-" + version + "-x86_64"
    esp = build / "esp.img"
    with esp.open("wb") as f:
        f.truncate(64 * 1024 * 1024)
    run("mkfs.fat", "-F", "32", "-n", "PYOS_EFI", esp)
    run("mmd", "-i", esp, "::/EFI", "::/EFI/BOOT")
    run("mcopy", "-i", esp, build / "BOOTX64.EFI", "::/EFI/BOOT/BOOTX64.EFI")
    run("mcopy", "-i", esp, dist / (base + ".elf"), "::/kernel.elf")
    shutil.copytree(build / "licenses", dist / "licenses", dirs_exist_ok=True)
    run("mmd", "-i", esp, "::/licenses")
    for notice in (build / "licenses").iterdir():
        run("mcopy", "-i", esp, notice, "::/licenses/" + notice.name)
    image = dist / (base + ".img")
    with image.open("wb") as f:
        f.truncate(80 * 1024 * 1024)
    run(
        "sgdisk",
        "--clear",
        "--new=1:2048:+64M",
        "--typecode=1:ef00",
        "--change-name=1:PyOS EFI System",
        image,
    )
    with image.open("r+b") as f, esp.open("rb") as source:
        f.seek(2048 * 512)
        shutil.copyfileobj(source, f)
    with tempfile.TemporaryDirectory(dir=build, prefix="iso-") as temp:
        tree = pathlib.Path(temp)
        shutil.copy2(esp, tree / "efi.img")
        (tree / "EFI/BOOT").mkdir(parents=True)
        shutil.copy2(build / "BOOTX64.EFI", tree / "EFI/BOOT/BOOTX64.EFI")
        shutil.copy2(dist / (base + ".elf"), tree / "kernel.elf")
        shutil.copytree(dist / "licenses", tree / "licenses")
        run(
            "xorriso",
            "-as",
            "mkisofs",
            "-V",
            "PYOS_" + version.replace(".", ""),
            "-e",
            "efi.img",
            "-no-emul-boot",
            "-o",
            dist / (base + ".iso"),
            tree,
        )
    revision = subprocess.check_output(
        ["git", "-C", str(ROOT / "runtime/micropython"), "rev-parse", "HEAD"], text=True
    ).strip()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if subprocess.run(["git", "diff", "--quiet", "HEAD"], cwd=ROOT).returncode:
        commit += " (modified)"
    compiler = subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0]
    tools = subprocess.check_output(
        [
            "dpkg-query",
            "-W",
            "gcc",
            "gnu-efi",
            "qemu-system-x86",
            "ovmf",
            "xorriso",
            "dosfstools",
            "mtools",
        ],
        text=True,
    )
    config = (build / "version.h").read_text()
    (dist / "BUILD-INFO.txt").write_text(
        "PyOS "
        + version
        + "\nSource: "
        + commit
        + "\nHost: "
        + platform.platform()
        + "\nCompiler: "
        + compiler
        + "\nMicroPython: "
        + revision
        + "\nFlags: freestanding, no PIE/red zone/SIMD, symbols enabled\n"
        + config
        + "\nBuild packages:\n"
        + tools
    )
    notes = ROOT / "docs/release-notes.md"
    if notes.exists():
        shutil.copy2(notes, dist / "RELEASE-NOTES.md")
    template = dist / ("PyOS-" + version + "-data.img")
    if template.exists():
        # Never bless a locally modified data image with a new release checksum.
        record = hashlib.sha256(template.read_bytes()).hexdigest() + "  " + template.name
        if template.is_symlink() or record not in (dist / "SHA256SUMS").read_text().splitlines():
            raise SystemExit(
                "Existing data template changed. Preserve it and rebuild in a clean checkout."
            )
    else:
        from data_disk import create

        create(template)
    artifacts = [dist / (base + ".elf"), image, dist / (base + ".iso"), template]
    (dist / "SHA256SUMS").write_text(
        "".join(hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name + "\n" for p in artifacts)
    )
    for document in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / document, dist / document)
    for path in artifacts:
        print(path, path.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
