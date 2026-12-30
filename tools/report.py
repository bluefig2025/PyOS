"""Validate the built images and retain evidence without editing historical reports."""

from pathlib import Path
import subprocess
from unittest.mock import patch
import os
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(log, *command, cwd=ROOT):
    print("$", *command, flush=True)
    with (ROOT / "build" / log).open("w") as f:
        process = subprocess.Popen(
            command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        for line in process.stdout:
            f.write(line)
            f.flush()
            print(line, end="", flush=True)
        if process.wait():
            raise SystemExit("Failed. See build/" + log)


def main():
    if not __debug__ or sys.flags.optimize:
        raise SystemExit("Guest assertions require Python without -O")
    run("unit.log", "make", "test", "test-graphics", "test-input", "test-storage", "test-ext2")
    run("regression.log", "python3", "tests/boot/test_boot.py", "--all")
    run("debug.log", "python3", "tests/integration/test_debug.py")
    # These checks exercise the original low-memory clients' widget and IPC contracts.
    with patch.dict(os.environ, PYOS_CLASSIC="1"):
        run("modes.log", "python3", "tests/desktop/modes.py")
        run("interaction.log", "python3", "tests/desktop/interactive.py", "--screenshots")
        run("workspaces.log", "python3", "tests/desktop/workspaces.py", "--screenshots")
        run("processes.log", "python3", "tests/desktop/processes.py", "--screenshots")
        run("processes-tcg.log", "python3", "tests/desktop/processes.py", "--tcg")
        run("multicore.log", "python3", "tests/desktop/multicore.py")
        run("storage.log", "python3", "tests/storage/guest_storage.py")
        run("persistence.log", "python3", "tests/storage/persistence.py")
        run("stress.log", "python3", "tests/desktop/stress.py")
    if os.getenv("PROFILE", "full") == "full":
        for test in (
            "desktop/init_guest",
            "storage/units",
            "desktop/signin",
            "desktop/system_tools",
            "storage/installation",
        ):
            run(test.split("/")[-1] + ".log", "python3", "tests/" + test + ".py")
        run("live-iso.log", "python3", "tests/desktop/live_iso.py")
        run("permissions.log", "python3", "tests/desktop/permissions.py")
        run("xmain.log", "python3", "tests/desktop/xmain.py")
        run("xmain-modes.log", "python3", "tests/desktop/xmain.py", "--modes")
        run("apps.log", "python3", "tests/desktop/apps.py")
        run("unix.log", "python3", "tests/desktop/unix_runtime.py")
        run("qt-modes.log", "python3", "tests/desktop/modes.py")
        run("qt-desktop.log", "python3", "tests/desktop/qt_desktop.py")
    run("source-audit.txt", "python3", "tools/audit.py")
    run("checksums.log","make","checksum")


if __name__ == "__main__":
    main()
