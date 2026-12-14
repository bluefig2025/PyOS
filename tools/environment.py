"""Read-only environment inventory for the build report."""
import json
import os
import pathlib
import platform
import shutil
import subprocess


def inventory():
    programs = ("gcc", "clang", "make", "nasm", "ld", "python3", "git", "qemu-system-x86_64", "xorriso", "mkfs.fat", "mformat", "gdb")
    ram = pathlib.Path("/proc/meminfo").read_text().splitlines()[:3]
    disk = shutil.disk_usage(pathlib.Path(__file__).resolve().parents[1])
    return {"platform": platform.platform(), "distribution": pathlib.Path("/etc/os-release").read_text(),
        "cpu_threads": os.cpu_count(), "memory": ram, "disk_free_bytes": disk.free,
        "tools": {name: shutil.which(name) for name in programs},
        "kvm_accessible": os.access("/dev/kvm", os.R_OK | os.W_OK),
        "ovmf": [str(p) for p in pathlib.Path("/usr/share/OVMF").glob("*.fd")],
        "packages": subprocess.check_output(["dpkg-query", "-W", "gcc", "clang", "make", "nasm", "binutils", "python3", "git", "qemu-system-x86", "ovmf", "xorriso", "dosfstools", "mtools", "gdb", "gnu-efi"], text=True)}


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
