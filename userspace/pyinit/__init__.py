from kernel import system


def start(context):
    fs = context.fs
    for path in ("/bin", "/dev", "/etc", "/home", "/home/user", "/proc", "/sys", "/tmp", "/usr", "/usr/bin", "/usr/lib"):
        fs.mkdir(path)
    fs.virtual("/proc/meminfo", system.memory_report)
    fs.virtual("/proc/uptime", lambda: str(system.uptime()) + "\n")
    fs.virtual("/proc/tasks", context.scheduler.report)
    fs.virtual("/sys/version", lambda: system.version() + "\n")
    fs.virtual("/sys/architecture", lambda: "x86_64\n")
    fs.write("/etc/hostname", "pyos\n")
    fs.write("/home/user/hello.py", "from pyos import system\nprint('Hello from PyOS!')\nprint(system.version())\n")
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

    def service():
        while True:
            yield 1000

    context.scheduler.register("pyinit-service", service())
    context.scheduler.step()
    context.log.log("INFO", "PyInit started")
    context.log.log("INFO", "PyShell ready")
    from desktop import install
    install(context)
    Shell(context).run()
