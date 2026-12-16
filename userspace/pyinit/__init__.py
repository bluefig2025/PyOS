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
    import pyhal
    import sys

    def import_stat(path):
        if not fs.exists(path):
            return 0
        return 1 if fs.node(path).directory else 2

    pyhal.mount(fs.read, import_stat, fs.open)
    sys.path.append("/home/user")
    sys.path.append("/usr/lib")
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

    context.scheduler.register("pyinit-service", service())
    context.scheduler.step()
    context.log.log("INFO", "PyInit started")
    context.log.log("INFO", "PyShell ready")
    from kernel.hardware import setup

    try:
        setup(context)
        from kernel.storage import discover

        discover(context)
        from kernel import devfs, sysfs, procfs

        devfs.install(context)
        procfs.install(context)
        sysfs.install(context)
        for path in ("/dev", "/sys", "/proc"):
            fs.mounts[path].ro = True
        context.scheduler.poll = context.hw.interrupts.poll
        from userspace import admin

        admin.install(context)
        context.hw.ready = True
    except Exception as e:
        sys.print_exception(e)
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
