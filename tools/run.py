"""Q35/OVMF launcher. Only generated image files are attached as storage."""

import argparse
import os
import pathlib
import shutil
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def command(
    serial=False,
    debug=False,
    medium="iso",
    serial_path=None,
    qmp_path=None,
    accel=None,
    variables=None,
    text=False,
    resolution="1024x768",
    disks=(),
    bridge=False,
    network=None,
):
    version = (ROOT / "VERSION").read_text().strip()
    qemu = os.environ.get("QEMU") or "qemu-system-x86_64"
    code = os.environ.get("OVMF_CODE") or "/usr/share/OVMF/OVMF_CODE_4M.fd"
    if not pathlib.Path(code).is_file():
        raise RuntimeError("OVMF_CODE is missing: " + code)
    acceleration = accel or os.environ.get("ACCEL") or "auto"
    if acceleration == "auto":
        acceleration = "kvm" if os.access("/dev/kvm", os.R_OK | os.W_OK) else "tcg"
    if acceleration not in ("kvm", "tcg"):
        raise ValueError("ACCEL must be auto, kvm or tcg")
    args = [
        qemu,
        "-rtc",
        "base=utc",
        "-machine",
        "q35,i8042=off" if medium == "usb" else "q35",
        "-accel",
        acceleration,
        "-cpu",
        "max",
        "-m",
        os.environ.get("MEMORY") or "2816M",
        "-smp",
        os.environ.get("CPUS") or "2",
        "-drive",
        "if=pflash,format=raw,readonly=on,file=" + code,
        "-drive",
        "if=pflash,format=raw,file=" + str(variables),
        "-no-reboot",
    ]
    if network is None:
        network = os.environ.get("NETWORK", "") in ("", "1")
    if network:
        args += ["-netdev", "user,id=n", "-device", "virtio-net-pci,disable-legacy=on,netdev=n"]
    else:
        args += ["-net", "none"]
    if resolution not in ("800x600", "1024x768", "1280x720", "1280x800", "1920x1080"):
        raise ValueError("unsupported boot resolution")
    args += [
        "-fw_cfg",
        "name=opt/pyos,string="
        + (
            "M"
            if os.environ.get("PYOS_MENU") == "1"
            else "T"
            if text
            else "C"
            if os.environ.get("PYOS_CLASSIC") == "1"
            else "L"
            if os.environ.get("PYOS_LEGACY") == "1"
            else "G"
        )
        + resolution
        + (" " + os.environ["PYOS_BOOT_OPTIONS"] if os.environ.get("PYOS_BOOT_OPTIONS") else ""),
    ]
    suffix = "iso" if medium == "usb" else medium
    image = pathlib.Path(os.environ.get("DIST_DIR") or ROOT / "dist") / (
        "PyOS-" + version + "-x86_64." + suffix
    )
    if medium == "installed" and not disks:
        raise ValueError("Use --installed with --virtio-disk PATH to a writable copy")
    if medium in ("iso", "usb"):
        args += ["-drive", "if=none,id=live,format=raw,readonly=on,file=" + str(image)]
        if medium == "usb":
            args += [
                "-device",
                "qemu-xhci,id=xhci",
                "-device",
                "usb-storage,bus=xhci.0,drive=live,bootindex=1",
                "-device",
                "usb-kbd,bus=xhci.0",
                "-device",
                "usb-mouse,bus=xhci.0",
            ]
        else:
            args += ["-device", "ide-cd,bus=ide.5,drive=live,bootindex=1"]
    elif medium != "installed":
        args += ["-drive", "format=raw,file=" + str(image) + ",if=virtio,readonly=on"]
    args += [
        "-serial",
        "unix:" + str(serial_path) + ",server=on,wait=off" if serial_path else "stdio",
    ]
    if bridge:
        args += ["-device", "pcie-root-port,id=dataPort,chassis=1"]
    sata = 0
    for i, (bus, path, ro) in enumerate(disks):
        path = pathlib.Path(path).resolve(strict=True)
        if (
            not path.is_file()
            or path.suffix.lower() != ".img"
            or path == image.resolve()
            or medium == "installed"
            and path.name == "home.img"
            or path.name.endswith("-x86_64.img")
            or path.name.startswith("PyOS-")
            or path.stat().st_size < 512
        ):
            raise ValueError("dedicated regular data .img required")
        drive = "data%d" % i
        args += [
            "-drive",
            "if=none,id=%s,file=%s,format=raw,readonly=%s"
            % (drive, str(path).replace(",", ",,"), "on" if ro else "off"),
        ]
        if bus == "ahci" and not ro:
            args += ["-device", "ide-hd,drive=%s,bus=ide.%d" % (drive, sata)]
            sata += 1
        elif bus == "nvme" and not ro:
            args += ["-device", "nvme,drive=" + drive + ",serial=PYOS-DISPOSABLE"]
        elif bus == "virtio":
            args += [
                "-device",
                "virtio-blk-pci,disable-legacy=on,drive="
                + drive
                + (",bus=dataPort" if bridge and i == 0 else ""),
            ]
        else:
            raise ValueError("read-only data requires VirtIO")
    if serial:
        args += ["-display", "none"]
    if qmp_path:
        args += ["-qmp", "unix:" + str(qmp_path) + ",server=on,wait=off"]
    else:
        args += ["-monitor", "none"]
    if debug:
        args += ["-S", "-gdb", "tcp:127.0.0.1:1234"]
    return args


def vars_copy(directory):
    source = os.environ.get("OVMF_VARS") or "/usr/share/OVMF/OVMF_VARS_4M.fd"
    dest = pathlib.Path(directory) / "OVMF_VARS.fd"
    shutil.copyfile(source, dest)
    return dest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", action="store_true")
    parser.add_argument("--debug", action="store_true")
    media = parser.add_mutually_exclusive_group()
    for kind in ("iso", "usb", "img", "installed"):
        media.add_argument("--" + kind, dest="medium", action="store_const", const=kind)
    parser.set_defaults(medium="iso")
    net = parser.add_mutually_exclusive_group()
    net.add_argument(
        "--network", dest="network", action="store_true", help="enable user networking (default)"
    )
    net.add_argument(
        "--offline", dest="network", action="store_false", help="start without a network adapter"
    )
    parser.set_defaults(network=None)
    parser.add_argument("--text", action="store_true")
    parser.add_argument("--resolution", default="1024x768")
    parser.add_argument("--virtio-disk", "--data-disk", action="append", default=[])
    parser.add_argument("--readonly-disk", action="append", default=[])
    parser.add_argument("--ahci-disk", action="append", default=[])
    args = parser.parse_args()
    disks = (
        [("virtio", p, False) for p in args.virtio_disk]
        + [("ahci", p, False) for p in args.ahci_disk]
        + [("virtio", p, True) for p in args.readonly_disk]
    )
    with tempfile.TemporaryDirectory(prefix="pyos-vm-") as temp:
        cmd = command(
            args.serial,
            args.debug,
            args.medium,
            variables=vars_copy(temp),
            text=args.text or args.serial,
            resolution=args.resolution,
            disks=disks,
            network=args.network,
        )
        cmd.remove("-no-reboot")
        print("Launching", " ".join(cmd), flush=True)
        result = subprocess.call(cmd, cwd=ROOT)
        raise SystemExit(result)


if __name__ == "__main__":
    main()
