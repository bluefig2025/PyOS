from kernel import system


def start(context):
    fs = context.fs
    for path in (
        "/bin",
        "/dev",
        "/etc",
        "/home",
        "/home/user",
        "/proc",
        "/sys",
        "/tmp",
        "/usr",
        "/usr/bin",
        "/usr/lib",
    ):
        fs.mkdir(path)
    from kernel.vfs import RAMFS

    for path in (
        "/boot",
        "/lib",
        "/mnt",
        "/opt",
        "/root",
        "/run",
        "/sbin",
        "/usr/share",
        "/usr/include",
        "/var",
        "/var/log",
        "/var/cache",
        "/var/lib",
    ):
        fs.mkdir(path)
    for path, kind in (("/sys", "sysfs"), ("/proc", "procfs"), ("/dev", "devfs")):
        volume = RAMFS()
        volume.kind = kind
        fs.mount(path, volume)
    fs.virtual("/proc/meminfo", system.memory_report)
    fs.virtual("/proc/uptime", lambda: str(system.uptime()) + "\n")
    fs.virtual("/proc/tasks", context.scheduler.report)
    fs.virtual("/sys/version", lambda: system.version() + "\n")
    fs.virtual("/sys/architecture", lambda: "x86_64\n")
    fs.write("/etc/hostname", "pyos\n")
    fs.write(
        "/home/user/hello.py",
        "from pyos import system\nprint('Hello from PyOS!')\nprint(system.version())\n",
    )
    import builtins
    import pyos_import

    builtins.open = fs.open
    pyos_import.install()
    context.log.log("INFO", "RAM filesystem initialized")
    from pyos import filesystem, console

    filesystem.bind(fs)
    console.bind(context.stdout)
    from userspace.pycoreutils import register
    from userspace.pyshell import Shell

    register(context)
    from kernel import processes

    processes.install(context)

    def service():
        while True:
            yield 1000
            if getattr(context, "init_ready", False) and fs.exists("/run/pyinit/power"):
                action = fs.read("/run/pyinit/power")
                fs.remove("/run/pyinit/power")
                if action in ("shutdown", "reboot"):
                    context.commands[action]([], context)
            if getattr(context, "init_ready", False):
                from kernel import elf

                if 1 not in elf.running and not fs.exists("/run/pyinit/stopping"):
                    context.log.log("ERROR", "PID 1 exited. Recovery console available.")
                    context.init_ready = False
                    if getattr(context, "desktop", None):
                        context.desktop.logout()

    context.scheduler.register("pyinit-service", service())
    context.scheduler.step()
    context.log.log("INFO", "PyInit started")
    context.log.log("INFO", "PyShell ready")
    from kernel.hardware import setup
    from kernel.boot import TimerFailure

    try:
        setup(context)
        from kernel.storage import discover

        discover(context)
        from kernel import devfs, sysfs, procfs

        devfs.install(context)
        procfs.install(context)
        sysfs.install(context)
        from kernel import diagnostics
        diagnostics.install(context)
        for path in ("/dev", "/sys", "/proc"):
            fs.mounts[path].ro = True
        inputs = [d.instance for d in context.hw.pci if d.driver == "xhci" and d.instance.inputs]

        def poll():
            context.hw.interrupts.poll()
            for host in inputs:
                host.poll()

        context.scheduler.poll = poll if inputs else context.hw.interrupts.poll
        from userspace import admin

        admin.install(context)
        from kernel import elf

        from kernel import installed

        installed.register(context)
        installed.switch(context)
        elf.install_system(fs)
        if getattr(fs, "installed", False) and not fs.mounts["/"].ro:
            fs.write("/etc/mtab", procfs.mount_report(fs))
        context.hw.ready = True
        if elf.available():
            start_manager(context)
    except TimerFailure:
        raise
    except Exception as e:
        context.recovery = True
        context.log.log("ERROR", "Early userspace recovery: " + str(e))
        __import__("traceback").print_exception(e)
    from desktop import install

    try:
        install(context)
        Shell(context).run()
    except BaseException as exc:
        # Preserve the original exception. Never try Python cleanup on a
        # native fault, failed initialization or interpreter exhaustion.
        if not isinstance(exc, (MemoryError, RuntimeError, ImportError)):
            prepare_restart(context)
        raise


def prepare_restart(c, synced=False):
    # All storage requests are synchronous. Before discarding the DMA arena,
    # stop the transports and disable MSI. No filesystem I/O on a crash.
    try:
        import pyhal

        if not c.hw.ready or c.fs.stopping:
            return
        if not synced and any(hasattr(v, "disk") and not v.ro for v in c.fs.mounts.values()):
            return
        for d in c.hw.pci:
            if d.state in ("PROBING", "FAILED"):
                return
        for d in c.hw.pci:
            if d.instance and d.state == "ACTIVE":
                d.instance.quiesce()
        pyhal._arm_restart()
    except BaseException:
        # Even a partially stopped controller makes warm restart unsafe.
        return


def start_manager(c):
    from kernel import elf, processes
    import pyhal

    f = c.fs
    if f.mounts["/"].ro:
        c.recovery = True
        c.log.log("WARNING", "Read-only root recovery console")
        return
    for path in (
        "/etc/pyinit",
        "/etc/pyinit/system",
        "/run/pyinit",
        "/run/pyinit/system",
        "/var/lib/pyinit",
        "/opt/bin",
    ):
        if not f.exists(path):
            f.mkdir(path)
    if not getattr(f, "installed", False):
        f.write("/etc/timezone", "UTC\n")
        f.writebytes("/sbin/init", f.readbytes("/usr/lib/pyos/pyinit/main.py"))
        f.node("/sbin/init").mode = 0o755
    app = elf.create(["/sbin/init"], c, "PyInit", user="root", init=True)
    start = pyhal.ticks_ms()
    while (
        app.pid in elf.running
        and not f.exists("/run/pyinit/ready")
        and pyhal.ticks_ms() - start < 65000
    ):
        c.scheduler.step()
        pyhal.idle()
    if app.pid not in elf.running:
        c.recovery = True
        c.log.log("ERROR", "PyInit failed: " + pyhal.processes(1)[10].decode(errors="replace"))
        return
    if not f.exists("/run/pyinit/ready"):
        c.recovery = True
        c.log.log("ERROR", "PyInit timeout, recovery console")
        return
    c.init_ready = True
    c.recovery = f.read("/run/pyinit/ready") != "graphical.target"
    c.log.log("INFO", "PyInit userspace PID %d after %d ms" % (app.pid, pyhal.ticks_ms() - start))

    def client(name):
        def command(args, ctx):
            proc = elf.create(["/bin/" + name, *args], ctx, name, user="root")
            return processes.foreground(proc.pid, ctx)

        return command

    for name in (
        "pyctl",
        "pyjournal",
        "systemctl",
        "journalctl",
        "pypkg",
        "pynetworkctl",
        "pyloginctl",
        "pydevctl",
        "pyresolvectl",
        "pytimedatectl",
    ):
        c.commands[name] = client(name)


def stop_manager(c):
    from kernel import elf
    import pyhal

    if 1 not in elf.running:
        return
    c.init_ready = False
    c.fs.write("/run/pyinit/stopping", "shutdown\n")
    deadline = pyhal.ticks_ms() + 4000
    while 1 in elf.running and pyhal.ticks_ms() < deadline:
        c.scheduler.step()
        pyhal.idle()
    if 1 in elf.running:
        raise OSError("PyInit shutdown timeout")
