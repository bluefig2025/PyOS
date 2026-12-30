"""Exercise real user page tables, traps and timer switches using QMP and COM1."""

import argparse
import ast
import re
import shutil
from guest import DesktopGuest, ROOT, subprocess, time, wait


def run(g, screenshots):
    def inspect(expr):
        data = g.cmd('kpython -c "import pyhal as h; print(' + expr + ')"')
        return ast.literal_eval(data.splitlines()[1])

    def available():
        return inspect("h.memory()[1]")

    def jobs():
        return {p[0]: p for p in inspect("h.processes()") if not p[12]}

    def launch(cmd):
        output = g.cmd("spawn " + cmd)
        match = re.search(r"\nPID (\d+)\n", output)
        assert match, output
        return int(match[1])

    def until(pid, state):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            row = jobs()[pid]
            if row[2] == state:
                return row
            time.sleep(0.03)
        raise AssertionError((pid, state, row))

    def collect(pid, expected, status=0):
        g.cmd("wait %d" % pid, expected)
        g.cmd("echo $?", "\n%d\n" % status)
        assert pid not in jobs()

    initial = available()
    drivers = inspect("h.processes()")
    assert [p[1] for p in drivers] == ["drv-block", "drv-input"]
    g.cmd("pyedit")
    baseline = available()
    assert baseline == initial - 2593 * 4096
    g.type("unsaved text")
    g.check("a.modified and a.area.text=='unsaved text'")
    # page-fault bits P, W, U, I distinguish supervisor, read-only, NX and absent.
    base = 0x400000000000
    for name, addr, error in (
        ("read", 0x4000000, 5),
        ("write", base, 7),
        ("execute", None, 21),
        ("guard", base + 0x19FF000, 4),
    ):
        pid = launch("--probe " + name)
        row = until(pid, "faulted")
        assert row[5] == 142 and row[7] == error, row
        if addr is None:
            assert base + 0x1A00000 <= row[6] < base + 0x1BE0000 and row[6] == row[8], row
        else:
            assert row[6] == addr, row
        assert available() == baseline
        g.cmd("output %d" % pid, "ring 3")
        collect(pid, "fault vector=14", 142)
    pid = launch("--probe copy")
    until(pid, "exited")
    collect(pid, "ring 3")
    print("PASS CPL3 fault containment, guard, NX, write protection and syscall bounds", flush=True)

    # No Python calls or voluntary yields in either infinite loop.
    first = launch("-c 'while True: pass'")
    second = launch("--probe spin")
    time.sleep(0.25)
    snapshot = jobs()
    assert available() == baseline - 2 * 2593 * 4096
    g.type(" still here")
    g.check("a.modified and a.area.text=='unsaved text still here'")
    g.cmd("ps", "pyinit-service")
    g.cmd("cat /proc/processes", "test-spin")
    g.cmd("pyterminal")
    g.type("python -c 'print(81+17)'\n")
    time.sleep(0.25)
    g.check("'98' in a.output and a.job is None")
    g.close()
    g.window("pyedit")
    latest = jobs()
    progress = [latest[p][4] - snapshot[p][4] for p in (first, second)]
    assert min(progress) > 1 and max(progress) <= 3 * min(progress), progress
    if len(inspect("h.cpu_info()")) == 1:
        assert abs(progress[0] - progress[1]) <= 1
    print(
        "PASS busy Python and native loops preempted while editing and running another script",
        progress,
        flush=True,
    )
    g.cmd("pytop")
    x, y, w, h = g.window("pytop")
    g.move(945, 620)
    time.sleep(0.7)
    g.check("a.selected==%d" % first)
    if screenshots:
        g.shot("processes")
    g.click(x + w - 80, y + 386)
    g.check("a.dialog is not None")
    g.key("ret")
    until(first, "killed")
    collect(first, "killed", 137)
    g.cmd("kill %d" % second)
    collect(second, "killed", 137)
    g.close()
    g.check("a.modified and a.area.text=='unsaved text still here'")
    g.close()
    g.key("ret")
    baseline = initial
    assert available() == baseline
    print("PASS PyTop and shell termination, live editor and page reclamation", flush=True)

    # Identical workloads occupy the same virtual addresses with different values.
    cmd = """-c 'import process; x=bytearray(65536); x[0]=process.getpid()%256; print(id(x)); process.sleep_ms(500); print(x[0])'"""
    p, q = launch(cmd), launch(cmd)
    until(p, "sleeping")
    until(q, "sleeping")
    a, b = [g.cmd("output %d" % i).splitlines()[1] for i in (p, q)]
    assert a == b and a.isdigit(), (a, b)
    for pid in (p, q):
        until(pid, "exited")
        collect(pid, "\n%d\n" % (pid % 256))
    assert available() == baseline
    print("PASS same virtual address, independent heaps and sleeping/wakeup", a, flush=True)
    # Reuse every slot, including the full-table and stale-PID paths.
    limit = int(re.search(r"#define PROCESS_LIMIT (\d+)",(ROOT/"hal/include/process.h").read_text())[1])
    assert limit >= 64
    slots = limit - len(drivers)
    ids = [launch("-c 'import process; process.sleep_ms(60000)'") for _ in range(slots)]
    g.cmd("spawn --probe spin", "process slots full")
    assert available() == baseline - slots * 2593 * 4096
    for pid in ids:
        g.cmd("kill %d" % pid)
        collect(pid, "killed", 137)
    assert available() == baseline
    for _ in range(15):
        pid = launch("-c 'import sys;sys.exit(7)'")
        until(pid, "exited")
        collect(pid, "pyos:", 7)
        assert available() == baseline
    g.cmd("kill %d" % ids[0], "no such process")
    assert not jobs()
    g.cmd("pyterminal")
    g.type("python -c 'while True: pass'\n")
    wait(g, "a and a.job is not None", 5)
    g.key("ctrl", "c")
    g.check("a.job is None and a.env['?']=='130'")
    g.type("python\n")
    time.sleep(0.18)
    g.type("x=19\n")
    time.sleep(0.15)
    g.type("x+23\n")
    time.sleep(0.15)
    g.check("'42' in a.output and a.repl is not None")
    if screenshots:
        for statement in ("import sys, math, json", "sys.implementation.name, sys.platform",
                          "math.sqrt(2)", "json.dumps(dict(answer=x+23))"):
            g.type(statement + "\n")
            time.sleep(0.2)
        g.check("'1.4142135623730951' in a.output and 'cpython' in a.output")
        g.shot("cpython")
    g.key("ctrl", "d")
    g.close()
    assert not jobs() and available() == baseline
    long_job = launch("-c \"print('z'*9000)\"")
    until(long_job, "exited")
    details = inspect("h.processes(%d)[9]" % long_job)
    assert details == 809, details
    g.cmd("wait %d" % long_job, "[output truncated]")
    g.cmd("echo pipe | python -c 'fd.write(1,fd.read(0,20))'", "\npipe\n")
    g.healthy()
    print(
        "PASS PID lifecycle, full table, Ctrl+C, persistent user REPL and no leaked frames", flush=True
    )

    # Large allocations use additional pages outside the initial mapping.
    g.cmd('python -c "a=bytearray(8388608);a[-1]=42;print(len(a),a[-1])"', "8388608 42")
    assert available() == baseline
    # These tracebacks belong to the child and are expected in the output log.
    for source, why in (
        ("import pyhal", "ModuleNotFoundError"),
        ("import kernel", "ModuleNotFoundError"),
        ("open('/tmp/../etc/denied','w')", "PermissionError"),
        ("bytearray(67108864)", "MemoryError"),
    ):
        g.cmd('python -c "' + source + '"', why)
        g.cmd("echo $?", "\n1\n")
    g.cmd("python -c 'print(12*12)'", "\n144\n")
    g.cmd("version", "PyOS " + g.version)
    assert not jobs() and available() == baseline
    assert b"CRITICAL" not in g.log
    print("PASS restricted imports, denied protected writes, heap exhaustion and recovery", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tcg", action="store_true")
    parser.add_argument("--screenshots", action="store_true")
    args = parser.parse_args()
    with DesktopGuest(
        accel="tcg" if args.tcg else None, label="process-tcg" if args.tcg else "process"
    ) as guest:
        run(guest, args.screenshots)
        guest.power("shutdown")
    if args.screenshots:
        dest = ROOT / "build/screenshots"
        dest.mkdir(exist_ok=True)
        for name in ("processes", "cpython"):
            src = ROOT / "build" / ("desktop-" + name + ".ppm")
            subprocess.run(["python3", "tools/ppm-to-png.py", str(src)], check=True)
            shutil.copyfile(src.with_suffix(".png"), dest / src.with_suffix(".png").name)
