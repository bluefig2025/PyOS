"""Exercise SMP, window ownership and VFS RPC on the actual boot image."""

import ast
import os
import re
from guest import DesktopGuest, time


def run(cpus, accel):
    os.environ["CPUS"] = str(cpus)
    with DesktopGuest(accel=accel, label="smp-%d-%s" % (cpus, accel or "auto")) as g:
        def inspect(expr):
            cmd = 'kpython -c "import pyhal as h; from kernel.main import context as c;print(' + expr + ')"'
            return ast.literal_eval(g.cmd(cmd).splitlines()[1])

        def spawn(code):
            result = g.cmd('spawn -c "' + code + '"')
            return int(re.search(r"PID (\d+)", result)[1])

        def script(code, expect):
            g.cmd('python -c "' + code + '"', expect)

        def end(pid):
            g.cmd("kill %d" % pid)
            g.cmd("wait %d" % pid, "killed")

        g.cmd("cat /proc/cpuinfo", "active CPUs %d" % cpus)
        base = inspect("h.memory()[1]")
        services = inspect("h.processes()")
        assert all(p[2] == "request" and p[12] for p in services) and len(services) == 2
        for p in services:
            g.cmd("kill %d" % p[0], "managed by the system")

        ids = [spawn("while True: pass") for _ in range(2 * cpus)]
        start = inspect("h.cpu_info()")
        time.sleep(0.35)
        finish = inspect("h.cpu_info()")
        delta = [a - b for a, b in zip(finish, start)]
        assert len(delta) == cpus and min(delta) >= 4, delta
        rows = inspect("h.processes()")
        active = [p for p in rows if p[0] in ids]
        assert len(active) == len(ids) and min(p[4] for p in active) > 0, rows
        mask = 0
        for row in active:
            mask |= row[11]
        assert mask == (1 << cpus) - 1, mask
        script("import process;print('cpu',process.cpu(),6*7)", " 42\n")
        for pid in ids:
            end(pid)
        assert inspect("h.memory()[1]") == base
        print("PASS CPU count", cpus, accel, "ticks per CPU", delta, "mask", hex(mask), flush=True)
        if cpus == 1:
            g.power("shutdown")
            return

        # Trusted diagnostic injection bypasses shell protection. Both workers
        # must recover on demand without leaking slots or physical pages.
        for service in services:
            g.cmd('kpython -c "import pyhal;pyhal.process_control(%d,False)"' % service[0])
        g.cmd('kpython -c "from kernel import workers;print(workers.protocol(\'geometry\',0,64,512))"',
              "(64, 512, False)")
        g.cmd("pyedit")
        g.type("unsaved during isolation")
        new = {p[1]:p[0] for p in inspect("h.processes()")}
        assert all(new[p[1]] > p[0] for p in services)
        print("PASS recovery of both driver workers after forced termination", flush=True)
        editor = inspect("c.desktop.active().pid")
        g.cmd("pycalculator")
        calc = inspect("c.desktop.active().pid")
        assert editor != calc
        g.type("30+12\n")
        g.check("a.expr=='42'")
        g.cmd("kill %d" % calc)
        time.sleep(0.08)
        g.check("a.pid==%d and a.modified and a.area.text=='unsaved during isolation'" % editor)
        g.close()
        g.key("ret")
        time.sleep(0.1)
        assert inspect("h.memory()[1]") == base
        print("PASS kill one isolated GUI client, preserve a second client's text and free memory", flush=True)

        script("import uapi as u;u.mkdir('/tmp/jobs');u.chdir('/tmp/jobs');print(u.getcwd())", "/tmp/jobs")
        script("import os;print(os.getcwd())", "\n/\n")
        script("f=open('/tmp/jobs/a','w+');f.write('abcd');f.seek(0);n=fd.dup(f.fileno());"
               "print(f.read(2),fd.read(n,2));fd.close(n);f.close()", "ab b'cd'")
        script("f=open('/tmp/jobs/a','ab');f.write(bytes([0,255]));f.close();"
               "print(open('/tmp/jobs/a','rb').read())", r"b'abcd\x00\xff'")
        script("import uapi as u;u.rename('/tmp/jobs/a','/tmp/jobs/b');print(u.stat('/tmp/jobs/b')['size'])",
               "\n6\n")
        script("f=open('/tmp/jobs/b','wb');print(f.write(b'x'*35000));f.close()", "35000")
        script("print(len(open('/tmp/jobs/b','rb').read()))", "35000")
        pid = spawn("import process;f=open('/tmp/jobs/b');process.sleep_ms(60000)")
        time.sleep(0.18)
        assert inspect("c.fs.refs.get('/tmp/jobs/b')") == 1
        g.cmd("rm /tmp/jobs/b", "busy")
        end(pid)
        assert not inspect("c.fs.refs.get('/tmp/jobs/b')")
        script("import uapi as u;u.remove('/tmp/jobs/b');u.rmdir('/tmp/jobs');print('done')", "\ndone\n")
        g.healthy()
        script("import process;print(len(process.exchange(b'bad'))>0)", "\nTrue\n")
        for source in ("open('/dev/console')", "open('/tmp/../sys/version','w')",
                       "open('/etc/hostname','a')", "fd.read(3,1)"):
            script(source, "PermissionError" if source.startswith("open") else "OSError: [Errno 9]")
        script("print(84//2)", "\n42\n")
        assert inspect("h.memory()[1]") == base
        assert not inspect("__import__('kernel.ipc',None,None,['clients']).clients")
        assert b"CRITICAL" not in g.log
        print("PASS per-process descriptors, multi-chunk binary I/O, cwd, bounded messages, cleanup", flush=True)
        g.power("shutdown")


if __name__ == "__main__":
    for n, acceleration in ((1, None), (4, None), (8, None), (4, "tcg")):
        run(n, acceleration)
