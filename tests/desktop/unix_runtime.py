"""Exercise the Linux ABI from stock ELF binaries on the boot image."""

from unittest.mock import patch
import os
import re
import time
from guest import DesktopGuest, Guest, wait
from qt_desktop import capture


def runtime():
    with patch.dict(os.environ, CPUS="4"), Guest(label="unix-runtime") as g:

        def run(code, expected, interpreter="python3"):
            result = g.cmd(interpreter + ' -c "' + code + '"', "\n" + expected + "\n")
            assert "Traceback" not in result, result

        run(
            "import threading as t,ctypes,sys;f=ctypes.CDLL(None).sched_getcpu;b=t.Barrier(5);v=set();workers=[t.Thread(target=lambda:(b.wait(),[v.add(f()) for _ in range(100)])) for i in range(4)];[a.start() for a in workers];b.wait();[a.join() for a in workers];print(sys._is_gil_enabled(), sorted(v))",
            "False [0, 1, 2, 3]",
            "python3t",
        )
        print("PASS GIL disabled, CPUs 0..3")
        run(
            "import ctypes as c;l=c.CDLL(None);s=l.syscall;s.restype=c.c_long;p=s(12,0);q=c.c_long(p+8192);assert s(12,q)==q.value;x=c.c_int.from_address(q.value-4);x.value=99;assert s(12,c.c_long(p))==p;assert s(12,q)==q.value;print('regrown',x.value)",
            "regrown 0",
        )
        print("PASS zero-filled heap pages after brk shrink and regrowth")
        run(
            "import socket as s,os;a,b=s.socketpair(1,5);r,w=os.pipe();s.send_fds(a,[b'x'],[w]);os.close(w);fd=s.recv_fds(b,1,1)[1][0];os.write(fd,b'pass');print(os.read(r,4))",
            "b'pass'",
        )
        run(
            "import mmap,os;f=open('/tmp/map','w+b');f.truncate(4198400);a=mmap.mmap(f.fileno(),0);b=mmap.mmap(f.fileno(),0);os.unlink('/tmp/map');f.close();a[-2:]=b'OK';a.close();print(b[-2:])",
            "b'OK'",
        )
        run(
            "import os,socket as s;a=s.socket(1);a.bind(bytes(1)+b'private');os.unshare(0x48000000);b=s.socket(1);b.bind(bytes(1)+b'private');print(a.getsockname()==b.getsockname())",
            "True",
        )
        run(
            "import ctypes as c,struct as s;l=c.CDLL(None,use_errno=True);b=c.create_string_buffer(s.pack('HBBI'*4,32,0,0,0,21,0,1,110,6,0,0,327693,6,0,0,2147418112));f=s.pack('H6xQ',4,c.addressof(b));print(l.prctl(38,1,0,0,0),l.prctl(22,2,f),l.syscall(110),c.get_errno())",
            "0 0 -1 13",
        )
        run(
            "import socket as s,os,struct;a,b=s.socketpair(1,5);b.setsockopt(1,16,1);a.send(b'x');print(struct.unpack('iII',b.recvmsg(1,32)[1][0][2])==(os.getpid(),os.getuid(),os.getgid()))",
            "True",
        )
        run(
            "import ctypes as c;p=c.CDLL(None).prctl;print(p(39,0,0,0,0),p(38,1,0,0,0),p(38,0,0,0,0),p(39,0,0,0,0))",
            "0 0 -1 1",
        )
        run(
            "import socket as s;a,b=s.socketpair(1,5);a.sendmsg([b'ab',b'cd']);a.send(b'ef');print(b.getsockopt(1,3),b.recv(6,2),b.recvmsg(2)[2],b.recv(6))",
            "5 b'abcd' 32 b'ef'",
        )
        run(
            "import ctypes as c;l=c.CDLL(None,use_errno=True);print(l.syscall(56,0x10000011,0,0,0,0),c.get_errno())",
            "-1 22",
        )
        run(
            "import socket,select;s,r=socket.socketpair();e=select.epoll();e.register(r,select.EPOLLIN|select.EPOLLET);s.send(b'a');print(len(e.poll(0)),len(e.poll(0)));r.recv(1);s.send(b'b');print(len(e.poll(0)),r.recv(1))",
            "1 0\n1 b'b'",
        )
        run(
            "import os,signal;signal.signal(10,lambda n,f: print('caught',n));os.kill(os.getpid(),10);print('alive')",
            "caught 10\nalive",
        )
        run(
            "import os,signal;signal.pthread_sigmask(0,[10]);os.kill(os.getpid(),10);print(10 in signal.sigpending());signal.signal(10,1);signal.pthread_sigmask(1,[10]);print('resumed')",
            "True\nresumed",
        )
        run(
            "import subprocess as s,os;p=s.Popen(['sleep','8'],start_new_session=True);print(os.getsid(p.pid)==p.pid);p.terminate();print(p.wait())",
            "True\n-15",
        )
        g.cmd("sh -c 'seq 1 21 | grep 1 | wc -l'", "\n12\n")
        run(
            "import os;os.umask(0o027);f=os.open('/tmp/aaa',66,0o666);os.pwrite(f,b'foo',0);os.link('/tmp/aaa','/tmp/bbb');os.ftruncate(f,2);s=os.stat('/tmp/bbb');print(oct(s.st_mode&511),s.st_nlink,os.pread(f,2,0),os.lseek(f,0,1))",
            "0o640 2 b'fo' 0",
        )
        run(
            "import socket,select;s,r=socket.socketpair();e=select.epoll();e.register(r,1);s.sendall(b'test');print(e.poll(.2)[0][0]==r.fileno(),select.select([r],[],[],0)[0]==[r],r.recv(4))",
            "True True b'test'",
        )
        run(
            "import socket as s;l=s.socket(1);l.bind('/tmp/sock');l.listen(1);c=s.socket(1);c.connect('/tmp/sock');a,_=l.accept();a.send(b'abc');a.shutdown(1);print(c.recv(4),c.recv(4))",
            "b'abc' b''",
        )
        run(
            "import os;f=os.open('/tmp/name',66);os.write(f,b'old');os.unlink('/tmp/name');open('/tmp/name','wb').write(b'new');print(os.fstat(f).st_nlink,os.pread(f,3,0),open('/tmp/name','rb').read())",
            "0 b'old' b'new'",
        )
        print(
            "PASS signal handling, sessions, pipeline, hard links, positioned IO and Unix sockets"
        )
        g.cmd(
            "pip install --no-index --find-links=/wheels msgpack xxhash markupsafe regex",
            "Successfully installed",
        )
        run(
            "import msgpack,xxhash,markupsafe,regex;print(msgpack.packb(42),xxhash.xxh32(b'a').hexdigest(),markupsafe.escape('<a>'),regex.findall('a+','baaa'))",
            "b'*' 550d7456 &lt;a&gt; ['aaa']",
        )
        g.cmd(
            "python3t -m pip install --no-index --find-links=/wheels MarkupSafe",
            "Successfully installed",
        )
        run(
            "import sys,markupsafe;print(markupsafe.escape('<>'),sys._is_gil_enabled())",
            "&lt;&gt; False",
            "python3t",
        )
        g.power("shutdown")
        print("PASS cp313 and cp313t wheels")


def xorg():
    with DesktopGuest(legacy=True, label="xorg") as g:

        def process_ids():
            return set(re.findall(r"^(\d+)\s+\S+", g.cmd("cat /proc/processes"), re.M))

        initial = process_ids()

        def start(command):
            out = g.cmd(command, "X.Org PID")
            pid = int(re.search("X.Org PID ([0-9]+)", out).group(1))
            wait(g, "a and a.app=='x11' and a.frames>=12", 90)
            return pid

        def clean():
            wait(g, "not d.windows")
            g.check("not __import__('kernel.shm',fromlist=['segments']).segments")
            g.check(
                "set(__import__('kernel.unix',fromlist=['bound']).bound)=={bytes([1,0])+b'/run/pyinit/control'+bytes(1)}"
            )
            state = g.cmd("ps")
            assert process_ids() == initial and "X11 " not in state, state

        def shell(cmd, expected):
            out = g.cmd("sh -c '" + cmd + "'")
            job = re.search(r"Use wait (\d+)", out)
            for _ in range(20):
                if not job:
                    break
                out = g.cmd("wait " + job.group(1))
                job = re.search(r"Use wait (\d+)", out)
            g.contains(out, expected)
            return out

        start("startx")
        extensions = shell("xdpyinfo | head -45", "The X.Org Foundation")
        for name in ("MIT-SHM", "XTEST", "XKEYBOARD", "GLX", "RENDER", "RANDR"):
            g.contains(extensions, name)
        tree = shell("xwininfo -root -tree", '"xeyes"')
        g.contains(tree, '"xclock"')
        g.move(605, 420)
        time.sleep(0.4)
        capture(g, "xorg")
        gl = shell("glxinfo -B", "OpenGL renderer string: softpipe")
        print([line.strip() for line in gl.splitlines() if "OpenGL version" in line])
        g.close()
        clean()
        pid = start("startx python3 -m pulse")
        wait(
            g,
            "b'SHA256' in __import__('kernel.processes',fromlist=['status']).status(a.pid)[10]",
            75,
        )
        shell("xwininfo -root -tree", "Fingerprint")
        g.cmd("output " + str(pid), "SHA256")
        capture(g, "xorg-qt")
        g.close()
        clean()
        pid = start("x11 xclient")
        g.click(520, 405)
        time.sleep(0.5)
        g.cmd("output " + str(pid), "X11 frame 1")
        g.key("a")
        clean()
        g.power("shutdown")
        print(
            "PASS X.Org, MIT-SHM, GLX, two clients, XTEST pointer and keyboard, shutdown and restart"
        )


if __name__ == "__main__":
    runtime()
    xorg()
