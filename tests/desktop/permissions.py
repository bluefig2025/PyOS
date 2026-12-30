"""Real glibc, coreutils, Python and PTY checks over the guest serial port."""

from guest import Guest

with Guest(label="permissions") as g:

    def code(s, expected, user="user"):
        text = g.cmd("runas " + user + ' python3 -c "' + s + '"', "\n" + expected + "\n")
        assert "Traceback" not in text, text

    def sh(s, expected, user="user"):
        return g.cmd("runas " + user + " sh -c '" + s + "'", expected)

    g.cmd("useradd alice", "uid=1001")
    g.cmd("useradd bob alice", "uid=1002")
    g.cmd("useradd eve", "uid=1003")
    sh("id; pwd; whoami", "groups=1002(bob),1001(alice)", "bob")
    sh(
        "umask 027; echo shared >/tmp/team; echo private >secret; chmod 600 secret; ls -l /tmp/team",
        "-rw-r-----",
        "alice",
    )
    sh("cat /tmp/team", "\nshared\n", "bob")
    sh("cat /tmp/team", "Permission denied", "eve")
    sh("cat /users/alice/secret", "Permission denied", "bob")
    sh("cat /users/alice/../alice/secret", "Permission denied", "bob")
    sh("echo fake >/tmp/team", "Permission denied", "bob")
    sh("chmod 666 /tmp/team", "Operation not permitted", "bob")
    sh("rm /tmp/team", "Operation not permitted", "bob")
    sh("ln /tmp/team /tmp/dup", "Operation not permitted", "eve")
    sh("ln -s /users/alice/secret /tmp/ref; cat /tmp/ref", "Permission denied")
    sh("cat /tmp/ref", "\nprivate\n", "root")
    sh("chown bob /tmp/team; ls -l /tmp/team", "bob alice", "root")
    sh("echo changed >/tmp/team; cat /tmp/team", "\nchanged\n", "bob")
    g.cmd('runas eve python3 -c "import os;os.setuid(0)"', "PermissionError")
    code(
        "import os;os.setgroups([]);os.setgid(1001);os.setuid(1001);print(os.getresuid(),os.getresgid(),os.getgroups())",
        "(1001, 1001, 1001) (1001, 1001, 1001) []",
        "root",
    )
    code(
        "import socket,struct,os;a,b=socket.socketpair();print(struct.unpack('3i',a.getsockopt(1,17,12))==(os.getpid(),1003,1003))",
        "True",
        "eve",
    )
    code(
        "import os,socket,ctypes;c=ctypes.CDLL(None);i=c.shmget(0,4096,384);os.setuid(1003);print(c.shmat(i,0,0),c.shmctl(i,0,0))",
        "-1 -1",
        "root",
    )
    g.cmd("groupadd staff", "Created group staff")
    g.cmd("useradd testuser staff", "Created testuser")
    sh("id", "(staff)", "testuser")
    print(
        "PASS account, group, traversal, symlink, sticky, ownership, credential and IPC checks",
        flush=True,
    )
    code(
        "import os,termios;m,s=os.openpty();termios.tcsetwinsize(m,(36,100));os.write(m,b'abc\\x7fD\\r');print(os.ttyname(s),os.get_terminal_size(s),os.read(s,12).hex());os.close(m);os.close(s);print(os.listdir('/dev/pts'))",
        "/dev/pts/0 os.terminal_size(columns=100, lines=36) 6162440a\n[]",
    )
    code(
        "import os,tty,select;m,s=os.openpty();tty.setraw(s);os.write(m,bytes([0,3,13,255]));print(select.select([s],[],[],0)[0]==[s],os.read(s,4).hex());os.close(m);print(os.read(s,1))",
        "True 00030dff\nb''",
    )
    code(
        "import os,pty;pid,m=pty.fork();pid or os.execl('/bin/sh','sh','-c','tty; echo ok >/dev/tty');print(os.waitpid(pid,0)[1],os.read(m,100).split())",
        "0 [b'/dev/pts/0', b'ok']",
    )
    code(
        "import os,pty;pid,m=pty.fork();pid or os.execl('/bin/sh','sh','-c','echo ready; exec sleep 6');os.read(m,100);os.write(m,bytes([3]));print(os.waitstatus_to_exitcode(os.waitpid(pid,0)[1]))",
        "-2",
    )
    print(
        "PASS PTY canonical erase, raw bytes, readiness, hangup, login tty and SIGINT", flush=True
    )
    code(
        "import os;os.mkdir('/tmp/dir');os.chdir('/tmp/dir');open('test','w').close();os.rename('/tmp/dir','/tmp/new');os.utime('test',ns=(433,1234567891));print(os.getcwd(),os.stat('test').st_mtime_ns,os.statvfs('.').f_bsize)",
        "/tmp/new 1234567891 4096",
    )
    code(
        "import subprocess as s,fcntl;f=open('/tmp/lock','w');fcntl.lockf(f,2);p=s.run(['python3','-c','import sys,fcntl;fcntl.lockf(open(sys.argv[1],sys.argv[2]),6)',f.name,f.mode],capture_output=True);print(p.returncode,b'BlockingIOError' in p.stderr)",
        "1 True",
    )
    code(
        "import os,signal;p=os.fork();p or os.execl('/bin/sleep','sleep','5');os.kill(p,19);print(os.WIFSTOPPED(os.waitpid(p,2)[1]));os.kill(p,18);print(os.WIFCONTINUED(os.waitpid(p,8)[1]));os.kill(p,9);print(os.waitpid(p,0)[1])",
        "True\nTrue\n9",
    )
    print("PASS rename, time, filesystem statistics, record locks, stop and continue", flush=True)
    g.power("shutdown")
