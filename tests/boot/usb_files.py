"""Exercise a file-extracted FAT32 USB, without PyOS's QEMU boot override."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from unittest.mock import patch

import test_boot
from test_boot import Guest, PROMPT, ROOT, TIMEOUT
from tools.run import command


class VisibleError(Exception):
    pass


class ManualUSB(Guest):
    def until(self, pattern, timeout=TIMEOUT):
        if pattern is not PROMPT or self.checks:
            return super().until(pattern, timeout)
        start = super().until(re.compile(rb"Waiting for Enter"), timeout)
        assert "[01] UEFI entry" in start and "chromebook ramboot=full" in start
        assert "Opening kernel.elf" not in start
        if self.label == "usb-missing":
            # OVMF text mode uses just two colours. Compare the menu with the
            # halted screen instead of using the graphical desktop threshold.
            shot = ROOT / "build" / "framebuffer-usb-missing.ppm"
            time.sleep(0.3)
            self.qcmd("screendump", {"filename": str(shot)})
            menu = shot.read_bytes()
            self.keyboard("\n")
            super().until(re.compile(rb"Photograph this screen"), timeout)
            assert b"PyOS stopped at Open kernel" in self.log
            time.sleep(0.3)
            self.qcmd("screendump", {"filename": str(shot)})
            screen = shot.read_bytes()
            assert menu != screen and len(set(screen.split(b"255\n", 1)[1])) >= 2
            raise VisibleError
        if self.label == "usb-entry1":
            self.keyboard("1")
            start += super().until(re.compile(rb"Extracted USB detected"), timeout)
        self.keyboard("\n")
        if self.label == "usb-relocated":
            assert "TEST reserved page at 80 MiB" in start
            start += super().until(re.compile(rb"Kernel relocated|PyOS stopped at"), timeout)
            assert "Kernel relocated" in start, start
        return start + super().until(pattern, timeout)


def test():
    name = f"PyOS-{Guest.version}-x86_64.iso"
    iso = Path(os.getenv("DIST_DIR") or ROOT / "dist") / name
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        # The launcher opens this fixture as a read-only raw USB disk.
        disk = base / name
        with disk.open("xb") as stream:
            stream.truncate(1024 << 20)
        subprocess.run(["sgdisk", "-n", "1:2048:-2048", "-t", "1:ef00", disk], check=True)
        subprocess.run(["mkfs.fat", "-F32", "--offset=2048", disk, "1046528"], check=True)
        files = base / "files"
        subprocess.run(
            ["xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/", files],
            check=True,
        )

        def copy(*entries):
            subprocess.run(
                ["mcopy", "-si", str(disk) + "@@1048576", *(files / f for f in entries), "::/"],
                check=True,
            )

        missing_kernel = True
        disable_pit = False

        def manual(*args, **kwargs):
            cmd = command(*args, **kwargs)
            pos = cmd.index("-fw_cfg")
            del cmd[pos : pos + 2]
            if missing_kernel:
                cmd[cmd.index("-cpu") + 1] = "max,hypervisor=off"
            if disable_pit:
                cmd[cmd.index("-machine") + 1] += ",pit=off"
            return cmd

        with patch.dict(os.environ, DIST_DIR=tmp), patch.object(test_boot, "command", manual):
            copy("EFI", "BUILD.TXT")
            try:
                with ManualUSB("usb", label="usb-missing"):
                    raise AssertionError("Booted without a kernel")
            except VisibleError:
                print("PASS manual USB menu and visible missing kernel error", flush=True)
            copy("kernel.elf", "APPS.IDX", "APPS.BIN")
            missing_kernel = False
            with ManualUSB("usb", label="usb-entry1", graphical=True) as g:
                assert b"X.Org :0 root presented" in g.log
                g.cmd("cat /proc/cmdline", "ramboot=full")
                g.cmd("pyhardware --touch", "protected probe")
                g.cmd("pyhardware --storage", '"RAM"')
                g.power("shutdown")
                print("PASS entry 1 extracted USB starts X", flush=True)
            with ManualUSB("usb", label="usb-files", graphical=True) as g:
                assert b"RAM boot: filesystem APPS.BIN" in g.log
                assert b"PyDesktop interactive" in g.log
                assert b"X.Org :0 root presented" in g.log
                g.cmd("pyhardware --touch", '"board"')
                g.cmd("pyhardware --storage", '"RAM"')
                g.cmd("pyhardware --storage", '"protected": true')
                g.cmd("cat /proc/cmdline", "chromebook ramboot=full")
                g.qcmd("system_powerdown")
                for _ in range(30):
                    if '"presses": 1' in g.cmd("pyhardware --power"):
                        break
                    time.sleep(0.1)
                else:
                    raise AssertionError("missing ACPI power event")
                g.cmd('kpython -c "from kernel.main import context as c;print(c.desktop.menu_name)"',
                      "\nSystem\n")
                g.power("shutdown")
                print("PASS extracted USB protected desktop", flush=True)

            # Interpose a test EFI application in the scratch volume alone.
            # The shipped loader and kernel must run unmodified.
            (base / "boot/uefi").mkdir(parents=True)
            (base / "build").mkdir()
            shutil.copyfile(ROOT / "tests/boot/reserve.c", base / "boot/uefi/main.c")
            subprocess.run(["bash", "-e", ROOT / "scripts/bootloader.sh"], cwd=base, check=True)
            target = str(disk) + "@@1048576"
            subprocess.run(
                ["mren", "-i", target, "::/EFI/BOOT/BOOTX64.EFI", "::/EFI/BOOT/PYOS.EFI"],
                check=True,
            )
            subprocess.run(
                ["mcopy", "-i", target, base / "build/BOOTX64.EFI", "::/EFI/BOOT/"],
                check=True,
            )
            disable_pit = True
            with ManualUSB("usb", label="usb-relocated", graphical=True) as g:
                assert b"X.Org :0 root presented" in g.log
                assert b"Preferred range busy" in g.log
                assert b"Timer interrupts stalled" in g.log
                assert b"Hardware timer ticks advance using LAPIC" in g.log
                def samples():
                    report = g.cmd("cat /proc/interrupts", "LAPIC timer vector=51")
                    assert "vector=32" not in report
                    return int(re.search(r"vector=51 count=(\d+)", report)[1])

                start = samples()
                time.sleep(0.2)
                assert samples() > start
                g.cmd("pyhardware --storage", '"protected": true')
                g.cmd("pyhardware --storage", '"RAM"')
                g.cmd("cat /proc/cpuinfo", "active CPUs 1")
                g.send("panic\r")
                trace = g.until(re.compile(rb"CRITICAL PANIC.*Automatic restart is disabled", re.S))
                assert "manual_panic+" in trace
                print("PASS relocated kernel, LAPIC without PIT, protected X desktop and panic symbols", flush=True)


if __name__ == "__main__":
    test()
