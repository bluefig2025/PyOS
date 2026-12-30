"""User-mode process control."""

import pyhal
import sys

from kernel import ipc, workers

PYTHON_VERSION = sys.version.split()[0]

DONE = ("exited", "faulted", "killed")
PROBES = ("read", "write", "execute", "guard", "copy", "spin")


def report():
    from kernel import elf

    lines = ["PID   NAME               STATE      SLICES PREEMPT STATUS  CPU MASK"]
    for p in pyhal.processes():
        pid, name, state, slices, preempt, status = p[:6]
        if state == "request":
            if pid in elf.running:
                app = elf.running[pid]
                if name == "child":
                    name = app.exe.split("/")[-1]
                    if app.parent and app.parent.pid == 1 and b"pyagent" in app.cmdline:
                        name = "pyagent-" + app.cmdline.split(b"\0")[-2].decode(errors="replace")
                state = "input" if app.waiting else "app"
            else:
                state = "event" if p[12] else "file I/O"
        lines.append(
            "%-5d %-18s %-10s %6d %7d %-7s 0x%x"
            % (pid, name[:18], state, slices, preempt, str(status) if state in DONE else "-", p[11])
        )
    return "\n".join(lines) + "\n"


def launch(argv, c, interactive=False):
    kind = 0
    if interactive:
        name, source, kind, argv = "python", "", 7, ["<stdin>"]
    elif len(argv) == 2 and argv[0] == "--probe" and argv[1] in PROBES:
        name, source, kind = "test-" + argv[1], "", PROBES.index(argv[1]) + 1
    elif len(argv) >= 2 and argv[0] == "-c":
        name, source, argv = "python", argv[1], ["<command>"] + argv[2:]
    elif len(argv) >= 2 and argv[0] == "-m":
        name, argv = "python", argv[1:]
        if not all(part.isidentifier() for part in argv[0].split(".")):
            raise ValueError("invalid module name")
        source = "import runpy, sys; runpy._run_module_as_main(sys.argv[0])"
    elif argv and not argv[0].startswith("-"):
        name = argv[0].split("/")[-1]
        source = c.fs.read(argv[0])
        argv = [c.fs.path(argv[0])] + argv[1:]
    else:
        raise ValueError(
            "use a script path, -m module, -c 'code' or --probe read|write|execute|guard|copy|spin"
        )
    if "\x00" in source or any("\x00" in arg for arg in argv):
        raise ValueError("invalid argument")
    args = "\x00".join(argv) + "\x00"
    try:
        pid = pyhal.spawn(name, source, args, kind, getattr(c, "stdin", None) or "")
        try:
            ipc.clients[pid] = ipc.Files(c.fs)
        except Exception:
            discard(pid)
            raise
        return pid
    except OSError as e:
        code = e.args[0]
        if code == 11:
            raise ValueError("process slots full, collect completed jobs with wait PID")
        if code == 22:
            raise ValueError("source, arguments and input must fit in 128 KiB")
        if code == 95:
            raise ValueError("CPU lacks NX support")
        raise


def status(pid):
    try:
        from kernel import elf

        state = pyhal.processes(pid)
        if pid in elf.running and elf.running[pid].waiting:
            return state[:2] + ("input",) + state[3:]
        return state
    except OSError:
        raise ValueError("no such process")


def display(p, out, offset=0):
    if len(p[10]) > offset:
        try:
            text = p[10][offset:].decode()
        except ValueError:
            text = repr(p[10][offset:])
        out.write(text)
    if p[9] and p[2] not in ("ready", "sleeping"):
        out.write("\n[output truncated]\n")
    if p[2] == "faulted":
        out.write(
            "PID %d fault vector=%d address=0x%x error=0x%x rip=0x%x\n"
            % (p[0], p[5] - 128, p[6], p[7], p[8])
        )
    elif p[2] == "killed":
        out.write("PID %d killed\n" % p[0])


def collect(p, out, offset=0):
    if p[2] not in DONE:
        raise ValueError("process is still active")
    reap(p[0])
    display(p, out, offset)
    return p[5]


def reap(pid):
    pyhal.process_control(pid, True)
    ipc.release(pid)


def stop(pid):
    try:
        pyhal.process_control(pid, False)
        ipc.release(pid)
    except OSError:
        if status(pid)[2] not in DONE:
            raise


def discard(pid):
    try:
        stop(pid)
        reap(pid)
    except (ValueError, OSError):
        pass


def line_input(pid, line):
    from kernel import elf

    if pid in elf.running:
        elf.running[pid].submit(line)
    else:
        pyhal.process_line(pid, line)


def foreground(pid, c, interactive=False):
    # Keep the desktop event loop asynchronous even for non-yielding code.
    if c is c.stdout and hasattr(c, "job"):
        c.job = pid
        c.printed = 0
        if interactive:
            c.repl = pid
        c.invalidate()
        return 0
    console = getattr(c, "stderr", c.stdout)
    graphical = bool(getattr(console, "graphical", False) or hasattr(c, "job"))
    deadline = pyhal.ticks_ms() + 1500
    while True:
        ipc.poll()
        p = status(pid)
        if p[2] in DONE:
            return collect(p, c.stdout)
        if p[2] == "input":
            if not interactive:
                raise ValueError("interactive task belongs to its terminal")
            display(p, c.stdout)
            line = console.readline(">>> ")
            if line == "\x04":
                discard(pid)
                return 0
            if line.endswith(":"):
                while True:
                    more = console.readline("... ")
                    if not more:
                        break
                    line += "\n" + more
            line_input(pid, line + "\n")
        elif graphical and pyhal.ticks_ms() >= deadline:
            console.write("PID %d still running. Use wait %d to collect output.\n" % (pid, pid))
            return 1
        elif not graphical:
            scan = pyhal.keyboard_read()
            key = console.keyboard.feed(scan) if scan >= 0 else None
            if key == "\x03" or pyhal.serial_read() == 3:
                stop(pid)
        if p[2] in ("ready", "request"):
            from kernel import elf

            if pid not in elf.running:
                pyhal.dispatch(pid)
        else:
            pyhal.idle()


def python(argv, c):
    if argv in (["-V"], ["--version"]):
        c.stdout.write("Python " + PYTHON_VERSION + "\n")
        return 0
    if argv[:2] == ["-m", "pip"]:
        from kernel import elf

        return elf.launch(argv, c)
    interactive = not argv
    if interactive and (
        getattr(c.stdout, "graphical", False) or getattr(c, "stderr", None) is not c.stdout
    ):
        raise ValueError("use PyTerminal for interactive Python")
    return foreground(launch(argv, c, interactive), c, interactive)


def spawn(argv, c):
    pid = launch(argv, c)
    c.stdout.write("PID %d\n" % pid)


def command(action):
    def run(argv, c):
        if len(argv) != 1:
            raise ValueError("expected PID")
        pid = int(argv[0])
        p = status(pid)
        if pid == 1:
            raise OSError(1, "protected init")
        if p[12] and (workers.protected(pid) or action != "kill"):
            raise ValueError("managed by the system")
        if action == "kill":
            stop(pid)
        elif action == "wait":
            if p[2] == "input":
                raise ValueError("interactive task belongs to its terminal")
            if p[2] in DONE:
                return collect(p, c.stdout)
            return foreground(pid, c)
        else:
            display(p, c.stdout)

    return run


def install(c):
    from kernel import accounts

    accounts.install(c)
    from kernel import elf

    c.commands["qt"] = elf.qt
    c.commands["x11-mini"] = elf.x11
    c.commands["x11"] = elf.startx
    c.commands["startx"] = elf.startx
    c.commands["python3"] = elf.launch
    c.commands["python3t"] = lambda argv, ctx: elf.launch(argv, ctx, elf.FREE)
    c.commands["sh"] = lambda argv, ctx: elf.launch(argv, ctx, "/bin/sh")
    c.commands["pip"] = lambda argv, ctx: elf.launch(["-m", "pip"] + argv, ctx)
    c.commands.update(
        {
            "python": python,
            "spawn": spawn,
            "kill": command("kill"),
            "wait": command("wait"),
            "output": command("output"),
        }
    )
    c.fs.virtual("/proc/processes", report)
    c.scheduler.service_io = ipc.poll
