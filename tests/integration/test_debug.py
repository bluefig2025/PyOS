"""Verify GDB can resume firmware and stop at the real native kernel entry."""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.run import command, vars_copy

VERSION = (ROOT / "VERSION").read_text().strip()

with tempfile.TemporaryDirectory(prefix="pyos-gdb-") as temp:
    base = pathlib.Path(temp)
    with (base / "qemu.log").open("w+") as log:
        vm = subprocess.Popen(command(True, True, network=False, serial_path=base / "serial.sock", variables=vars_copy(temp)), stdout=log, stderr=log)
        try:
            time.sleep(0.3)
            result = subprocess.run(["gdb", "-batch", str(pathlib.Path(os.getenv("BUILD_DIR","build")) / "pyos-v1" / (os.getenv("PROFILE","full")+"-"+os.getenv("BUILD_TYPE","development")) / "build/cp/kernel.elf"),
                "-ex", "set pagination off", "-ex", "target remote 127.0.0.1:1234",
                "-ex", "hbreak kernel_entry", "-ex", "continue", "-ex", "info registers rip", "-ex", "detach"],
                capture_output=True, text=True, timeout=45)
            output = result.stdout + result.stderr
            (ROOT / "build/gdb-results.log").write_text(output)
            assert result.returncode == 0 and re.search(r"Breakpoint 1, (?:0x[0-9a-f]+ in )?kernel_entry \(", output), output
            print("PASS GDB: resumed UEFI and stopped at kernel_entry with symbols")
        finally:
            vm.terminate()
            try:
                vm.wait(timeout=5)
            except subprocess.TimeoutExpired:
                vm.kill()
                vm.wait()
