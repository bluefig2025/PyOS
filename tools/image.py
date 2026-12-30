"""Assemble one hybrid UEFI ISO, publishing only after successful authoring."""

import os, shutil, subprocess, sys, tempfile
from pathlib import Path


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def main(dest):
    build = Path("build")
    version = Path("VERSION").read_text().strip()
    epoch = os.getenv("SOURCE_DATE_EPOCH")
    with tempfile.TemporaryDirectory(dir=build, prefix="disc-") as tmp:
        tree = Path(tmp)
        esp = tree / "efi.img"
        with esp.open("xb") as f:
            f.truncate(64 << 20)
        run("mkfs.fat", "--invariant", "-F", "32", "-s", "1", "-n", "PYOS_EFI", esp)
        run("mmd", "-i", esp, "::/EFI", "::/EFI/BOOT")
        (tree / "EFI/BOOT").mkdir(parents=True)
        entries = {
            "EFI/BOOT/BOOTX64.EFI": build / "BOOTX64.EFI",
            "kernel.elf": build / "kernel.elf",
            "BUILD.TXT": build / "os-release",
        }
        if os.environ["PROFILE"] != "minimal":
            entries["APPS.IDX"] = build / "apps/index"
            os.link(build / "apps/blob", tree / "APPS.BIN")
        for name, source in entries.items():
            shutil.copyfile(source, tree / name)
            run("mcopy", "-i", esp, tree / name, "::/" + name)
        shutil.copytree(build / "runtime-licenses", tree / "licenses")
        shutil.copyfile(build / "host-packages.txt", tree / "licenses" / "host-packages.txt")
        for name in ("THIRD_PARTY_NOTICES.md", "LICENSE", "dependencies.lock", "debian13.lock"):
            shutil.copyfile(name, tree / "licenses" / name)
        stamp = []
        if epoch:
            import time

            stamp = [
                "--modification-date=" + time.strftime("%Y%m%d%H%M%S00", time.gmtime(int(epoch)))
            ]
            for path in sorted(tree.rglob("*")) + [tree]:
                os.utime(path, (int(epoch), int(epoch)))
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".pyos-") as output:
            temp = Path(output) / dest.name
            run(
                "xorriso",
                "-as",
                "mkisofs",
                "-quiet",
                "-R",
                "-V",
                "PYOS_" + version.replace(".", ""),
                *stamp,
                "-efi-boot-part",
                "--efi-boot-image",
                "-e",
                "efi.img",
                "-no-emul-boot",
                "-o",
                temp,
                tree,
            )
            temp.replace(dest)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
