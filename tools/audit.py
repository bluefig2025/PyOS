"""Physical source counts. Subsystems are subsets of runtime Python."""

import argparse
import os
import collections
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def tracked(directory):
    from build import sources
    return list(sources(directory))


def audit():
    def table():
        return collections.defaultdict(lambda: dict(files=0, lines=0, bytes=0))

    def count(target, name, path):
        data = path.read_bytes()
        target[name]["files"] += 1
        target[name]["lines"] += len(data.splitlines())
        target[name]["bytes"] += len(data)

    totals, subsystems = table(), table()
    groups = {
        "graphics": "PyGraphics",
        "pyinput": "PyInput",
        "desktop": "PyDesktop",
        "gui": "PyGUI",
        "applications": "Graphical applications",
    }
    for path in tracked(ROOT):
        rel = path.relative_to(ROOT)
        name, top, suffix = rel.as_posix(), rel.parts[0], path.suffix.lower()
        subsystem = {
            "kernel/devices.py": "PyDriver",
            "kernel/pci.py": "PyPCI",
            "kernel/acpi.py": "PyACPI",
            "kernel/dma.py": "DMA",
            "drivers/virtio.py": "VirtIO transport",
            "kernel/elf.py": "ELF application ABI",
            "kernel/sockets.py": "Sockets",
            "drivers/virtnet.py": "VirtIO Network",
            "drivers/virtblk.py": "VirtIO Block",
            "drivers/ahci.py": "AHCI",
            "kernel/partitions.py": "Partition parsing",
            "kernel/vfs.py": "VFS",
            "kernel/fat.py": "FAT32",
            "kernel/devfs.py": "DevFS",
            "kernel/sysfs.py": "SysFS",
            "kernel/procfs.py": "ProcFS",
            "kernel/descriptors.py": "File descriptors",
            "kernel/block.py": "PyBlock",
        }.get(name)
        if subsystem:
            count(subsystems, subsystem, path)
        if name in ("drivers/font.py", "graphics/atlas.py"):
            category = "Generated font resources"
        elif name == "graphics/icons.py":
            category = "Generated icon resources"
        elif (
            top in ("tests", "tools", "scripts")
            or top == "runtime"
            and (
                suffix == ".sh"
                or suffix == ".py"
                and (rel.parts[1] != "apps" or path.name == "bundle.py")
            )
            or path.name == "Makefile"
            or suffix in (".mk", ".ld", ".bat")
        ):
            if path.name != "Makefile" and suffix not in (
                ".py",
                ".ps1",
                ".c",
                ".h",
                ".sh",
                ".bat",
                ".mk",
                ".ld",
            ):
                continue
            category = (
                "Tests (including native tests)" if top == "tests" else "Build and launch tools"
            )
        elif suffix == ".py":
            category = "First-party Python"
            group = groups.get(top)
            if name == "desktop/compositor.py":
                group = "PyCompositor"
            elif name == "drivers/keyboard.py":
                group = "PyInput"
            if group:
                count(subsystems, group, path)
        elif suffix in (".c", ".h"):
            category = "First-party C (including headers)"
        elif suffix == ".s":
            category = "First-party Assembly"
        else:
            continue
        count(totals, category, path)
    for folder in ("build/cp",):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and path.suffix in (".c", ".h") and "fmt" not in path.parts:
                count(totals, "Generated C and headers", path)
    return {
        "Source": dict(sorted(totals.items())),
        "Python subsets": dict(sorted(subsystems.items())),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    result = audit()
    if parser.parse_args().json:
        print(json.dumps(result, indent=2))
    else:
        for group, rows in result.items():
            print(group + " | Files | Physical lines | Bytes")
            print("---|---:|---:|---:")
            for name, row in rows.items():
                print(name, row["files"], row["lines"], row["bytes"], sep=" | ")
            print()
