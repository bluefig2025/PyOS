"""Additional clients for the X.Org System menu."""

TOOLS = {
    "pyservices": "PyServices",
    "pylogs": "PyLogs",
    "pypackages": "PyPackages",
    "pydisks": "PyDisks",
    "pynetwork": "PyNetwork",
    "pymonitor": "PyMonitor",
    "pyusers": "PyUsers",
    "pyarchive": "PyArchive",
    "pyimage": "PyImage",
    "pyinstaller": "PyOS Installer",
}


def admin_command(args, c):
    if not args or args[0] not in ("pyservices", "pypackages", "pyusers", "pyinstaller"):
        raise ValueError("pyadmin pyservices | pypackages | pyusers | pyinstaller /dev/vdX")
    d = c.desktop
    if not d or not getattr(d, "x11", False):
        raise ValueError("requires an active X desktop")
    installer = args[0] == "pyinstaller"
    if installer:
        if len(args) != 2 or not args[1].startswith("/dev/") or args[1][5:] not in c.fs.disks:
            raise ValueError("specify one blank VirtIO device")
    elif len(args) != 1:
        raise ValueError("unexpected arguments")
    proc = d.launch(args[0], args[1] if installer else None)
    proc.xservice.authorized = True
    if installer:
        proc.xservice.target = args[1]
    c.log.log("INFO", "Authorized " + args[0] + " PID " + str(proc.pid))


def operation(service, op, args):
    if not getattr(service, "authorized", False):
        raise PermissionError("Open with pyadmin from the administrator console")
    c = service.context
    if service.app == "pyusers" and op in ("useradd", "groupadd") and len(args) == 1:
        c.commands[op](list(args), c)
        return True
    if service.app == "pyinstaller" and op == "install":
        from kernel.installed import steps

        if not hasattr(service, "job"):
            if list(args) != [service.target]:
                raise PermissionError("target mismatch")
            service.job = steps(c, service.target[5:])
        return next(service.job, None)
    raise PermissionError("unsupported operation")
