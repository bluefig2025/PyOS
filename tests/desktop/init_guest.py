"""Management tests use actual user processes on the booted ISO."""

from guest import Guest, time
import re, json

with Guest("iso", label="pyinit") as g:

    def cmd(command, expected=None):
        out = g.cmd(command, expected)
        assert "Traceback" not in out, out
        return out

    def unit(name, contents):
        cmd("runas root sh -c 'printf " + '"' + contents + '" > /etc/pyinit/system/' + name + "'")

    cmd("cat /proc/1/status", "PPid:\t0")
    cmd("kill 1", "protected")
    cmd('sh -c "pyctl stop network.service"', "administrator required")
    cmd('sh -c "echo nope >/etc/pyinit/enabled"', "Permission denied")
    cmd('sh -c "pypkg install pynano"', "administrator required")
    cmd("pyctl list-dependencies graphical.target", "basic.target")
    cmd("pyctl start identity.timer", "OK")
    cmd("pyctl list-timers", "identity.service")
    time.sleep(2.4)
    cmd("pyctl show identity.service", '"exit": 0')
    cmd("pyctl mask identity.service", "OK")
    cmd("pyctl stop identity.service", "OK")
    cmd("pyctl start identity.service", "masked")
    cmd("pyctl unmask identity.service", "OK")
    unit("fail.service", r"[Service]\nType=oneshot\nExecStart=/bin/false\n")
    cmd("pyctl daemon-reload", "reloaded")
    cmd("pyctl start fail.service", "failed")
    cmd("pyctl show fail.service", '"exit": 1')
    unit("cycle.target", r"[Unit]\nRequires=cycle.target\n")
    cmd("pyctl daemon-reload", "cycle")
    cmd("rm /etc/pyinit/system/cycle.target")
    cmd("pyctl daemon-reload", "reloaded")
    print("PASS PID 1, permissions, graph, timer, mask, reload, failure and cycle", flush=True)
    seen = set()
    cmd("pyctl reset-failed network.service", "OK")
    for i in range(8):
        out = cmd("pyctl restart network.service", "OK")
        out = cmd("pyctl show network.service")
        seen.add(re.search(r'"pid": (\d+)', out)[1])
        if i == 4:
            cmd("pyctl restart network.service", "start limit")
            cmd("pyctl reset-failed network.service", "OK")
        time.sleep(0.15)
    assert len(seen) == 8
    cmd("pyjournal -b -u network.service", "deactivating")
    cmd("pyjournal -k", "Python kernel started")
    cmd("pyjournal --disk-usage", "bytes")
    cmd("sh -c 'sleep 0.2 & exit 0'")
    time.sleep(0.7)
    cmd("pyjournal -u pyinit", "collected orphan")
    print("PASS eight real restarts and kernel/service logs", flush=True)
    for i in range(3):
        cmd("pypkg install pynano", "OK")
        cmd("pypkg verify pynano", "Integrity OK")
        cmd('sh -c "nano --version"', "PyNano 26.0")
        cmd("pypkg remove pynano", "OK")
    cmd("pypkg install pycoreutils --dry-run", "Plan install pygrep pycoreutils")
    cmd("pypkg install pycoreutils", "OK")
    cmd("sh -c 'pycat /etc/os-release | pygrep ID | pywc'", "3 3 ")
    cmd("pypkg remove pygrep", "still required")
    cmd('sh -c "pycat /root/private"', "Permission denied")
    cmd('sh -c "pyhead -n 2 /etc/os-release"', "VERSION_ID=26.0")
    cmd("sh -c 'pycat /no-such-file'", "No such file")
    cmd("sh -c 'pytail -n -1'", "line count")
    print("PASS package cycling, dependency refusal, pipelines and errors")
    g.power("shutdown")
