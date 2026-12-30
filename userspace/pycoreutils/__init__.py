"""Independent Python utilities; no GNU implementation code is incorporated."""

from kernel import system


def arity(argv, low, high=None):
    if len(argv) < low or (high is not None and len(argv) > high):
        raise ValueError("invalid argument count")


def help_cmd(argv, c):
    arity(argv, 0, 0)
    c.stdout.write(" ".join(sorted(c.commands)) + "\n")


def echo(argv, c):
    c.stdout.write(" ".join(argv) + "\n")


def clear(argv, c):
    arity(argv, 0, 0)
    c.stdout.clear()


def pwd(argv, c):
    arity(argv, 0, 0)
    c.stdout.write(c.fs.cwd + "\n")


def cd(argv, c):
    arity(argv, 0, 1)
    c.fs.chdir(argv[0] if argv else c.env["HOME"])


def ls(argv, c):
    import stat

    options = set()
    paths = []
    for arg in argv:
        if arg.startswith("-"):
            options.update(arg[1:])
        else:
            paths.append(arg)
    if options - set("la") or len(paths) > 1:
        raise ValueError("ls [-la] [path]")
    fs = c.fs
    path = fs.path(paths[0] if paths else ".")
    if fs.node(path).directory:
        names = [n for n in fs.listdir(path) if "a" in options or not n.startswith(".")]
    else:
        names = [path]
    if "l" not in options:
        c.stdout.write("  ".join(names) + "\n")
        return
    for name in names:
        item = fs.stat(name if name.startswith("/") else path.rstrip("/") + "/" + name)
        mode = item["mode"] | (stat.S_IFDIR if item["directory"] else stat.S_IFREG)
        c.stdout.write(
            "%s %4d %4d %9d %s\n"
            % (stat.filemode(mode), item["uid"], item["gid"], item["size"], name)
        )


def cat(argv, c):
    if not argv:
        if getattr(c, "stdin", None) is None:
            raise ValueError("input required")
        c.stdout.write(c.stdin)
    for path in argv:
        c.stdout.write(c.fs.read(path))


def touch(argv, c):
    arity(argv, 1)
    for path in argv:
        if not c.fs.exists(path):
            c.fs.write(path, "")
        elif c.fs.node(path).directory or c.fs.node(path).provider:
            raise OSError("not a writable file")


def mkdir(argv, c):
    arity(argv, 1)
    for path in argv:
        c.fs.mkdir(path)


def rmdir(argv, c):
    arity(argv, 1)
    for path in argv:
        c.fs.remove(path, True)


def rm(argv, c):
    arity(argv, 1)
    for path in argv:
        c.fs.remove(path)


def cp(argv, c):
    arity(argv, 2, 2)
    c.fs.copy(argv[0], argv[1])


def mv(argv, c):
    arity(argv, 2, 2)
    c.fs.move(argv[0], argv[1])


def uname(argv, c):
    arity(argv, 0, 1)
    if argv and argv[0] != "-a":
        raise ValueError("usage: uname [-a]")
    c.stdout.write("PyOS " + c.env["HOSTNAME"] + " " + system.version() + " x86_64 PyKernel\n")


def version(argv, c):
    arity(argv, 0, 0)
    c.stdout.write("PyOS " + system.version() + "\n")


def hostname(argv, c):
    arity(argv, 0, 1)
    if argv:
        if not 1 <= len(argv[0]) <= 63 or not all(
            ch.isalpha() or ch.isdigit() or ch in ".-" for ch in argv[0]
        ):
            raise ValueError("invalid hostname")
        c.fs.preference("hostname", argv[0] + "\n")
        c.env["HOSTNAME"] = argv[0]
        if hasattr(c, "context"):
            c.context.env["HOSTNAME"] = argv[0]
    c.stdout.write(c.env["HOSTNAME"] + "\n")


def uptime(argv, c):
    arity(argv, 0, 0)
    c.stdout.write("up %d seconds\n" % system.uptime())


def free(argv, c):
    arity(argv, 0, 0)
    c.stdout.write(system.memory_report())


def ps(argv, c):
    arity(argv, 0, 0)
    from kernel.processes import report

    c.stdout.write(report() + c.scheduler.report())


def dmesg(argv, c):
    arity(argv, 0, 0)
    c.stdout.write(c.log.read())


def env(argv, c):
    arity(argv, 0, 0)
    for key in sorted(c.env):
        c.stdout.write(key + "=" + c.env[key] + "\n")


def application_globals(c, filename):
    def output(*values, **kwargs):
        c.stdout.write(
            kwargs.get("sep", " ").join(str(v) for v in values) + kwargs.get("end", "\n")
        )

    return {
        "fd": getattr(c, "fd", None),
        "__name__": "__main__",
        "__file__": filename,
        "print": output,
        "open": c.fs.open,
    }


def execute(source, namespace, c, expression=False):
    try:
        if expression:
            try:
                value = eval(source, namespace)
                if value is not None:
                    c.stdout.write(repr(value) + "\n")
                return 0
            except SyntaxError:
                pass
        exec(source, namespace)
        return 0
    except SystemExit as error:
        if error.args and isinstance(error.args[0], int):
            return error.args[0]
        return 0
    except Exception as error:
        import sys

        __import__("traceback").print_exception(error)
        c.stdout.write(type(error).__name__ + ": " + str(error) + "\n")
        return 1


def kpython(argv, c):
    # Explicitly privileged compatibility path for kernel developers.
    if not argv:
        raise ValueError("privileged command requires -c or a trusted file")
    if argv[0] == "-c":
        arity(argv, 2, 2)
        source, filename = argv[1], "<command>"
    else:
        source, filename = c.fs.read(argv[0]), c.fs.path(argv[0])
    namespace = application_globals(c, filename)
    namespace["argv"] = argv if argv[0] != "-c" else [filename]
    return execute(source, namespace, c)


def panic(argv, c):
    """Deliberately halt the guest through the kernel's fatal-error path."""
    arity(argv, 0, 0)
    import pyhal

    # This deliberate diagnostic has a healthy VFS. Never do I/O from panic().
    from userspace.pyinit import prepare_restart

    c.fs.sync()
    prepare_restart(c, synced=True)
    pyhal.panic()


def reboot(argv, c):
    arity(argv, 0, 0)
    import pyhal

    quiesce(c)
    pyhal.reboot()


def shutdown(argv, c):
    arity(argv, 0, 0)
    import pyhal

    quiesce(c)
    # Do not issue a Q35-specific power command to an unknown chipset.
    q35 = any(d.vendor == 0x8086 and d.product == 0x29C0 for d in c.hw.pci)
    if not q35:
        c.stdout.graphical = False
        c.stdout.clear()
        c.stdout.write("PyOS stopped. You can power off this computer.\n")
    pyhal.shutdown(int(q35))


def register(context):
    context.commands.update(
        {
            "help": help_cmd,
            "echo": echo,
            "clear": clear,
            "pwd": pwd,
            "cd": cd,
            "ls": ls,
            "cat": cat,
            "touch": touch,
            "mkdir": mkdir,
            "rmdir": rmdir,
            "rm": rm,
            "cp": cp,
            "mv": mv,
            "uname": uname,
            "version": version,
            "hostname": hostname,
            "uptime": uptime,
            "free": free,
            "ps": ps,
            "dmesg": dmesg,
            "env": env,
            "kpython": kpython,
            "panic": panic,
            "reboot": reboot,
            "shutdown": shutdown,
        }
    )


def quiesce(c):
    from userspace.pyinit import stop_manager
    display=getattr(c,"desktop",None)
    if getattr(display,"x11",False):display.shutdown_session()
    stop_manager(c)
    c.fs.stopping = True
    try:
        c.fs.sync()
        for d in c.fs.disks.values():
            d.mount = ""
        for dev in c.hw.pci:
            if dev.instance and dev.state == "ACTIVE":
                # Live media remain busy until shutdown. Once all writes are
                # synchronized, stop DMA as on a supervisor restart.
                dev.instance.quiesce()
        c.log.log("INFO", "Storage synchronized and stopped")
    except Exception as e:
        c.fs.stopping = False
        c.log.log("ERROR", "shutdown synchronization: " + str(e))
        raise
