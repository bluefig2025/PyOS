"""Actual artifact tests: UEFI, serial command IO, QMP keyboard and framebuffer."""
import argparse
import json
import os
import pathlib
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.run import command, vars_copy
TIMEOUT = int(os.environ.get("BOOT_TIMEOUT", "45"))
PROMPT = re.compile(rb"pyos:[^\r\n]*\$ $")


class Guest:
    version = (ROOT / "VERSION").read_text().strip()

    def __init__(self, medium="iso", accel=None, label=None, graphical=False, resolution="1024x768",disks=(),bridge=False):
        self.disks,self.bridge=disks,bridge
        self.graphical, self.resolution = graphical, resolution
        self.medium, self.accel = medium, accel
        self.label = label or medium + "-" + (accel or "auto")
        self.temp = tempfile.TemporaryDirectory(prefix="pyos-test-")
        self.base = pathlib.Path(self.temp.name)
        self.log, self.checks = bytearray(), 0

    def __enter__(self):
        (ROOT/"build").mkdir(exist_ok=True)
        self.stderr = (self.base / "stderr.log").open("w+")
        self.process = subprocess.Popen(command(True, medium=self.medium,
            serial_path=self.base / "serial.sock", qmp_path=self.base / "qmp.sock",
            # Keep unrelated test guests offline unless a test requests networking.
            network=os.environ.get("NETWORK", "0") == "1",
            disks=self.disks,bridge=self.bridge,accel=self.accel, text=not self.graphical, resolution=self.resolution, variables=vars_copy(self.base)), stdout=self.stderr, stderr=self.stderr)
        try:
            self.serial = self.connect("serial.sock")
            self.qmp = self.connect("qmp.sock")
            self.qmp_file = self.qmp.makefile("rwb", buffering=0)
            self.qmp_file.readline()
            self.qcmd("qmp_capabilities")
            boot = self.until(PROMPT)
            for marker in ("PyOS UEFI bootstrap", "Boot services terminated", "PyKernel native entry", "Physical memory initialized", "CPython initialized", "Python kernel started", "Framebuffer console initialized", "Hardware timer ticks advance", "RAM filesystem initialized", "PyInit started", "PyShell ready"):
                self.contains(boot, marker)
            print("BOOT", self.label, "reached PyShell", flush=True)
            return self
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise

    def connect(self, name):
        end = time.monotonic() + TIMEOUT
        while time.monotonic() < end:
            s = socket.socket(socket.AF_UNIX)
            try:
                s.connect(str(self.base / name))
                s.settimeout(5)
                return s
            except OSError:
                s.close()
                if self.process.poll() is not None:
                    raise RuntimeError("QEMU exited during startup")
                time.sleep(0.05)
        raise TimeoutError("QEMU socket: " + name)

    def qcmd(self, name, arguments=None):
        msg = {"execute": name}
        if arguments is not None:
            msg["arguments"] = arguments
        self.qmp_file.write(json.dumps(msg).encode() + b"\n")
        while True:
            result = json.loads(self.qmp_file.readline())
            if "error" in result:
                raise AssertionError(result)
            if "return" in result:
                return result["return"]

    def until(self, pattern, timeout=TIMEOUT):
        out = bytearray()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if select.select([self.serial], [], [], 0.1)[0]:
                data = self.serial.recv(65536)
                if not data:
                    raise RuntimeError("serial closed: " + out.decode(errors="replace"))
                out.extend(data)
                self.log.extend(data)
                if b"CRITICAL PANIC" in out and b"CRITICAL PANIC" not in pattern.pattern:
                    raise AssertionError(out.decode(errors="replace"))
                if pattern.search(out):
                    return out.decode(errors="replace").replace("\r", "")
        raise TimeoutError("waiting for " + repr(pattern.pattern) + ": " + out.decode(errors="replace"))

    def send(self, text):
        self.serial.sendall(text.encode())

    def cmd(self, text, expected=None):
        self.send(text + "\r")
        result = self.until(PROMPT)
        self.checks += 1
        if expected is not None:
            self.contains(result, expected)
        return result

    def contains(self, result, expected):
        assert expected in result, repr(expected) + " not found in " + repr(result)
        self.checks += 1

    def screenshot(self):
        path = ROOT / "build" / ("framebuffer-" + self.label + ".ppm")
        self.qcmd("screendump", {"filename": str(path)})
        content = path.read_bytes()
        assert content.startswith(b"P6\n")
        assert len(set(content[content.find(b"255\n") + 4:])) > 3, "blank framebuffer"
        self.checks += 1

    def keyboard(self, text):
        for char in text:
            key = "ret" if char == "\n" else "spc" if char == " " else char
            self.qcmd("human-monitor-command", {"command-line": "sendkey " + key + " 20"})
            time.sleep(0.04)

    def power(self, verb):
        self.send(verb + "\r")
        assert self.process.wait(timeout=10) == 0, "QEMU did not exit after " + verb
        self.checks += 1

    def __exit__(self, *error):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        (ROOT / "build" / ("boot-" + self.label + ".log")).write_bytes(self.log)
        self.stderr.seek(0)
        (ROOT / "build" / ("qemu-" + self.label + ".log")).write_text(self.stderr.read())
        for name in ("serial", "qmp_file", "qmp", "stderr"):
            stream = getattr(self, name, None)
            if stream:
                stream.close()
        self.temp.cleanup()


def full(medium, accel=None):
    with Guest(medium, accel) as g:
        for cmd, expected in (("version", f"\nPyOS {g.version}\n"), ("uname", "x86_64 PyKernel"),
                ("uptime", "seconds"), ("pwd", "\n/\n"), ("help", "shutdown"),
                ("hostname", "\npyos\n"), ("env", "HOME=/home/user"),
                ("mkdir /tmp/test", None), ("cd /tmp/test", "pyos:/tmp/test$ "),
                ("touch hello.txt", None), ("ls", "hello.txt"), ("cat hello.txt", None),
                ("cp hello.txt copy.txt", None), ("mv copy.txt renamed.txt", None),
                ("rm renamed.txt", None), ("ls", "hello.txt"),
                ("ps", "pyinit-service sleeping"), ("dmesg", "INFO PyShell ready"),
                ("cat /missing", "no such file"), ("nonesuch", "unknown command"),
                ("echo $?", "\n127\n"), ("cp", "invalid argument count"),
                ("echo 'broken", "unclosed quote"), ("rm /tmp", "wrong file type"),
                ("python /home/user/hello.py", "Hello from PyOS!")):
            g.cmd(cmd, expected)
        memory = g.cmd("free", "GCFree:")
        total = int(re.search(r"PhysicalTotal: (\d+)", memory).group(1))
        available = int(re.search(r"PhysicalAvailable: (\d+)", memory).group(1))
        installed = g.qcmd("query-memory-size-summary")["base-memory"]
        assert 128 * 1024 * 1024 < available < total <= installed
        g.cmd('kpython -c "from pyos import filesystem as f; f.write(\'/tmp/test/hello.txt\', \'REAL_CONTENT\')"')
        g.cmd("cat hello.txt", "\nREAL_CONTENT")
        g.cmd("cp hello.txt content-copy")
        g.cmd("cat content-copy", "\nREAL_CONTENT")
        g.cmd("mv content-copy content-renamed")
        g.cmd("cat content-renamed", "\nREAL_CONTENT")
        g.cmd("cat content-copy", "no such file")
        g.cmd("rm content-renamed")
        g.cmd("cat content-renamed", "no such file")
        g.cmd('kpython -c "with open(\'/tmp/open.txt\', \'w\') as f: f.write(\'OPEN_OK\')"')
        g.cmd("cat /tmp/open.txt", "\nOPEN_OK")
        g.cmd('kpython -c "from pyos import filesystem as f; f.write(\'/home/user/checkmod.py\', \'answer=42\'); import checkmod; print(checkmod.answer)"', "\n42\n")
        g.cmd('python -c "from pathlib import Path;p=Path(\'/home/user/runmodule.py\');p.write_text(\'import sys; print(__name__,sys.argv[1])\');print(p.read_text())"', "import sys; print(__name__,sys.argv[1])\n")
        g.cmd("python -m runmodule 123", "\n__main__ 123\n")
        g.cmd("python --version", "Python 3.13.5")
        g.cmd('python -c "import sys,math,json,checkmod;print(sys.implementation.name,sys.version.split()[0],sys.platform,math.sqrt(2),json.dumps([checkmod.answer]))"',
              "cpython 3.13.5 pyos 1.4142135623730951 [42]")
        g.cmd('python -c "from decimal import Decimal;import statistics,dataclasses,hashlib,sys;print(Decimal(1)/8,statistics.mean([1,2]),hashlib.sha256(sys.argv[1].encode()).hexdigest())" PyOS',
              "0.125 1.5 afa53f4b0c588b2903f514825b882bdb6b1cf54e336a79cee758c524f1a2c79c")
        g.cmd('python -c "import datetime,time;t=time.monotonic();time.sleep(0.03);print(datetime.datetime.now().year>=2025,time.monotonic()>t)"', "True True")
        g.cmd('python -c "import gc; a=[bytearray(1024) for i in range(200)]; gc.collect(); print(len(a), len(a[199]))"', "\n200 1024\n")
        g.cmd('kpython -c "import pyhal; p=pyhal.alloc_pages(1); print(p % 4096)"', "\n0\n")
        after = g.cmd("free")
        assert int(re.search(r"PhysicalAvailable: (\d+)", after).group(1)) == available-4096
        g.cmd('python -c "bytearray(128*1024*1024)"', "MemoryError")
        g.cmd('kpython -c "import pyhal; pyhal.alloc_pages(1048576)"', "MemoryError")
        g.cmd('python -c "1//0"', "ZeroDivisionError")
        g.cmd('kpython -c "import pyhal; pyhal.fill(-1, 0, 1, 1, 0)"', "ValueError")
        g.cmd("version", f"\nPyOS {g.version}\n")
        a = g.cmd('kpython -c "import pyhal; print(pyhal.ticks_ms())"')
        time.sleep(0.05)
        b = g.cmd('kpython -c "import pyhal; print(pyhal.ticks_ms())"')
        assert int(re.search(r"\n(\d+)\n", b).group(1)) > int(re.search(r"\n(\d+)\n", a).group(1))
        g.cmd('python -c "import sys; sys.exit(7)"')
        g.cmd("echo $?", "\n7\n")
        g.cmd('kpython -c "from kernel.main import context as c; t=c.scheduler.register(\'integration\',(x for x in [20,0])); c.scheduler.step(); print(t.state)"', "\nsleeping\n")
        time.sleep(0.08)
        g.cmd('python -c "print(t.state,t.runs)"', "NameError")
        g.cmd('kpython -c "from kernel.main import context as c; print(c.scheduler.tasks[-1].state,c.scheduler.tasks[-1].runs)"', "\ncomplete 2\n")
        g.cmd('kpython -c "from kernel.main import context as c; t=c.scheduler.register(\'event-test\',(x for x in [(\'wait\',\'wake\'),0])); c.scheduler.step(); print(t.state)"', "\nwaiting\n")
        g.cmd('kpython -c "from kernel.main import context as c; c.scheduler.notify(\'wake\'); print(c.scheduler.tasks[-1].state); print(c.scheduler.cancel(c.scheduler.tasks[-1].id))"', "\nrunnable\nTrue\n")
        g.send("python\r")
        g.until(re.compile(rb">>> $"))
        g.send("print(2 + 2)\r")
        g.contains(g.until(re.compile(rb">>> $")), "\n4\n")
        g.send('print("PYOS_RUNTIME_TEST")\r')
        g.contains(g.until(re.compile(rb">>> $")), "\nPYOS_RUNTIME_TEST\n")
        g.send("\x04")
        g.until(PROMPT)
        g.keyboard("version\n")
        g.contains(g.until(PROMPT), f"\nPyOS {g.version}\n")
        for key in ("e", "c", "h", "o", "spc", "shift-a", "shift-1", "ret"):
            g.qcmd("human-monitor-command", {"command-line": "sendkey " + key + " 20"})
            time.sleep(0.04)
        g.contains(g.until(PROMPT), "\nA!\n")
        g.qcmd("human-monitor-command", {"command-line": "sendkey up 20"})
        time.sleep(0.04)
        g.keyboard("\n")
        g.contains(g.until(PROMPT), "\nA!\n")
        g.cmd("clear")
        g.cmd("version", f"PyOS {g.version}")
        g.screenshot()
        g.cmd('kpython -c "from pyos import console; console.write(\'scroll\\n\'*70)"', "scroll\n")
        g.cmd("rm hello.txt")
        g.cmd("cd /")
        g.cmd("rmdir /tmp/test")
        g.power("shutdown")
        print("PASS", g.label, g.checks, "checks; serial, PS/2, framebuffer, poweroff", flush=True)
        return g.checks


def warm_start(g, keyboard=False):
    if keyboard:
        g.qcmd("human-monitor-command", {"command-line": "sendkey f5 50"})
    else:
        g.send("restart\r")
    result = g.until(PROMPT)
    for marker in ("Warm kernel restart requested", "PyKernel native entry",
                   "CPython initialized", "PyInit started", "PyShell ready"):
        g.contains(result, marker)
    assert g.log.count(b"PyOS UEFI bootstrap") == 1
    assert g.log.count(b"Boot services terminated") == 1
    assert "CRITICAL PANIC" not in result
    if g.graphical:
        g.contains(result, "PyDesktop interactive")
    g.cmd("cat /proc/cpuinfo", "active CPUs %d" % len(g.qcmd("query-cpus-fast")))
    processes = g.cmd("ps", "drv-block")
    g.contains(processes, "drv-input")
    assert "spin" not in processes
    g.cmd('python -c "print(6*7)"', "\n42\n")


def hard_halt(g):
    # Neither input path may revive a fatal panic or a confirmed halt.
    g.send("restart\r")
    g.qcmd("human-monitor-command", {"command-line": "sendkey f5 40"})
    time.sleep(0.25)
    assert not select.select([g.serial], [], [], 0)[0]
    assert g.qcmd("query-status")["running"]
    for cpu in g.qcmd("query-cpus-fast"):
        regs = g.qcmd("human-monitor-command", {
            "command-line": "info registers", "cpu-index": cpu["cpu-index"]})
        assert "HLT=1" in regs and "CPL=0" in regs, regs
        g.checks += 1


def manual_panic(accel=None, graphical=False):
    """Require an actual guest halt, not a reset hidden by QEMU's -no-reboot."""
    label = "panic-desktop" if graphical else "panic-text"
    with Guest("iso", accel, label, graphical) as g:
        g.cmd("help", "panic")
        g.cmd("panic extra", "invalid argument count")
        cpus = g.qcmd("query-cpus-fast")
        g.cmd("cat /proc/cpuinfo", "active CPUs %d" % len(cpus))
        for _ in cpus:
            g.cmd("spawn --probe spin", "PID ")
        if graphical:
            g.cmd("pyterminal")
            time.sleep(0.25)
            g.screenshot()
            previous = (ROOT / "build" / ("framebuffer-" + label + ".ppm")).read_bytes()
            # The X terminal is an unprivileged PTY. Use the trusted PyShell.
            if b"X.Org :0 root presented" in g.log:g.send("panic\r")
            else:g.keyboard("panic\n")
        else:
            g.send("panic\r")
        diagnostic = g.until(re.compile(
            rb"CRITICAL PANIC: Manual panic requested from PyShell.*?"
            rb"Kernel stopped\. Automatic restart is disabled\.\r?\n", re.S))
        g.contains(diagnostic, "[F5] Restart kernel in place")
        for field in ("CPU: ", "RIP: ", "RSP: ", "Kernel call trace", "manual_panic+"):
            g.contains(diagnostic, field)
        assert "Traceback (most recent call last)" not in diagnostic
        g.screenshot()
        frame = ROOT / "build" / ("framebuffer-" + label + ".ppm")
        halted = frame.read_bytes()
        if graphical:
            # Console text must appear over the desktop without clearing it.
            assert halted != previous
            # The first line starts flush at (0, 0). The desktop directly
            # after the last 8x16 cell must still be visible.
            width = len(f"PyOS {g.version}  x86_64  /  kernel diagnostics") * 8
            before = previous.split(b"\n", 3)[3]
            after = halted.split(b"\n", 3)[3]
            stride = int(halted.split(b"\n", 2)[1].split()[0]) * 3
            for y in range(16):
                start = y * stride
                end = start + width * 3
                assert after[end:end + 48] == before[end:end + 48]
                if y % 2:
                    assert after[start:end] == after[start - stride:end - stride]
            assert after.startswith(bytes.fromhex("8adfff"))
            assert halted[-1024*120*3:] == previous[-1024*120*3:]
        g.send("version\r")
        time.sleep(2)
        assert g.process.poll() is None and g.qcmd("query-status")["running"]
        assert not select.select([g.serial], [], [], 0)[0], "guest resumed or rebooted"
        for cpu in cpus:
            if not cpu["cpu-index"]:  # Only the BSP wakes to check input.
                continue
            regs = g.qcmd("human-monitor-command", {
                "command-line": "info registers", "cpu-index": cpu["cpu-index"]})
            assert "HLT=1" in regs and "CPL=0" in regs, regs
            g.checks += 1
        g.screenshot()
        assert frame.read_bytes() == halted, "panic screen changed after halt"
        warm_start(g, keyboard=graphical)
        g.send("panic\r")
        g.until(re.compile(rb"CRITICAL PANIC: Manual.*?Kernel stopped\. Automatic restart is disabled\.\r?\n", re.S))
        if graphical:
            g.qcmd("human-monitor-command", {"command-line": "sendkey esc 40"})
        else:
            g.send("halt\r")
        g.until(re.compile(rb"System halted\. Automatic restart is disabled\.\r?\n"))
        hard_halt(g)
        print("PASS", label, "warm restart and explicit halt", flush=True)
        return g.checks


def restart_storage(accel, bus):
    with tempfile.TemporaryDirectory(prefix="pyos-restart-") as tmp:
        disk = pathlib.Path(tmp) / "scratch.img"
        from tools.data_disk import create
        create(disk)
        with Guest("iso", accel, "restart-" + bus, disks=[(bus, disk, False)]) as g:
            g.cmd("mount", "/home fat32 rw")
            g.cmd("echo saved > /home/user/warm.txt")
            g.cmd("touch /tmp/old-session")
            g.send("panic\r")
            g.until(re.compile(rb"CRITICAL PANIC: Manual.*?Kernel stopped\. Automatic restart is disabled\.\r?\n", re.S))
            warm_start(g)
            g.cmd("mount", "/home fat32 rw")
            g.cmd("cat /home/user/warm.txt", "saved")
            assert "old-session" not in g.cmd("ls /tmp")
            g.cmd("echo again > /home/user/warm.txt")
            g.cmd("sync")
            g.cmd("cat /home/user/warm.txt", "again")
            # A real exception with writable storage cannot promise a sync.
            g.send('kpython -c "raise BaseException(\'writable mount\')"\r')
            out = g.until(re.compile(rb"CRITICAL PANIC: Python.*?System halted\. Automatic restart is disabled\.\r?\n", re.S))
            assert "[F5]" not in out
            hard_halt(g)
            print("PASS", bus, "saved files, fresh RAM and unsafe restart refusal", flush=True)
            return g.checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--medium", choices=["img", "iso", "both"], default="iso")
    parser.add_argument("--accel", choices=["kvm", "tcg"])
    args = parser.parse_args()
    count = 0
    for medium in (("img", "iso") if args.medium == "both" else (args.medium,)):
        count += full(medium, args.accel)
    if args.all:
        with Guest("iso", "tcg") as g:
            g.cmd("version", f"\nPyOS {g.version}\n")
            g.cmd("python /home/user/hello.py", "Hello from PyOS!")
            g.power("reboot")
            print("PASS TCG boot, Python application, platform reset", flush=True)
            count += g.checks
        count += manual_panic(args.accel, graphical=True)
        count += manual_panic("tcg")
        for bus in ("virtio", "ahci"):
            count += restart_storage(args.accel, bus)
        with Guest("iso", args.accel, "panic-traceback", graphical=True) as g:
            g.cmd("pyfiles")
            time.sleep(0.2)
            g.screenshot()
            frame = ROOT / "build/framebuffer-panic-traceback.ppm"
            before = frame.read_bytes()
            # BaseException reaches the supervisor entry point. Ordinary script
            # errors are isolated and must never trigger a system panic.
            g.send('kpython -c "raise BaseException(\'traceback verification\')"\r')
            diagnostic = g.until(re.compile(
                rb"CRITICAL PANIC: Python kernel terminated.*?Kernel stopped\. Automatic restart is disabled\.\r?\n", re.S))
            for marker in ("Traceback (most recent call last)", 'File "kernel/main.py"',
                           "BaseException: traceback verification", "runtime_start+"):
                g.contains(diagnostic, marker)
            g.screenshot()
            after = frame.read_bytes()
            assert after != before and after[-1024*120*3:] == before[-1024*120*3:]
            assert "Text console restored" not in diagnostic
            warm_start(g)
            g.power("shutdown")
            print("PASS supervisor traceback and desktop restart", flush=True)
            count += g.checks
        with Guest("iso", args.accel, "panic-driver") as g:
            # Simulate an incomplete hardware setup. A normal Python import
            # error in a command is handled locally and never enters panic.
            g.cmd('kpython -c "raise ImportError(\'test import\')"', "ImportError: test import")
            g.cmd('kpython -c "from kernel.main import context; context.hw.ready=False"')
            g.send("panic\r")
            result = g.until(re.compile(
                rb"CRITICAL PANIC: Manual.*?System halted\. Automatic restart is disabled\.\r?\n", re.S))
            assert "[F5]" not in result
            hard_halt(g)
            print("PASS restart blocked when hardware setup is incomplete", flush=True)
            count += g.checks
        for name, vector in (("divide", 0), ("opcode", 6), ("protection", 13), ("page", 14), ("double", 8)):
            with Guest("iso", args.accel, "fault-" + name) as g:
                g.send('kpython -c "import pyhal; pyhal._test_fault(\'' + name + '\')"\r')
                result = g.until(re.compile(rb"CRITICAL PANIC: native exception.*?System halted\. Automatic restart is disabled\.\r?\n", re.S))
                g.contains(result, "vector=0x%016x" % vector)
                for marker in ("CR2: ", "RAX: ", "Kernel call trace"):
                    g.contains(result, marker)
                if name == "page":
                    g.contains(result, "Page fault (#PF)")
                    g.screenshot()
                assert b"[F5]" not in g.log
                hard_halt(g)
                print("PASS native", name, "exception diagnostics", flush=True)
                count += g.checks
    print("ALL BOOT TESTS PASSED:", count, "checks", flush=True)


if __name__ == "__main__":
    main()
