def mount_report(f):
    return "".join(
        "%s %s %s %s 0 0\n"
        % (
            "/dev/" + v.disk.name if hasattr(v, "disk") else v.kind,
            p,
            v.kind,
            "ro" if v.ro else "rw",
        )
        for p, v in f.mounts.items()
    )


def install(c):
    import pyhal

    f, r = c.fs, c.hw
    f.mkdir("/proc/1")

    def status():
        from kernel import elf

        proc = elf.running.get(1)
        if not proc:
            return "State: offline\n"
        return (
            proc.proc_data("/proc/self/status")
            .decode()
            .replace("Name:\tpython", "Name:\t" + pyhal.processes(1)[1])
        )

    f.virtual("/proc/1/status", status)
    f.virtual(
        "/proc/1/cmdline",
        lambda: __import__("kernel.elf", fromlist=["running"]).running[1].cmdline.decode(),
    )
    f.virtual("/proc/kmsg", c.log.read)
    f.mkdir("/proc/sys")
    f.mkdir("/proc/sys/kernel")
    f.virtual("/proc/sys/kernel/osrelease", lambda: pyhal.VERSION + "\n")
    f.virtual("/proc/sys/kernel/hostname", lambda: f.read("/etc/hostname"))
    f.virtual("/etc/mtab", lambda: mount_report(f))

    import json
    f.virtual("/proc/battery", lambda: json.dumps(r.battery.read()) + "\n")
    from drivers import virtnet
    if virtnet.adapter and virtnet.adapter.dynamic:
        f.virtual("/etc/resolv.conf", virtnet.resolver)

    def sessions():
        from kernel import elf

        if getattr(getattr(c, "desktop", None), "locked", False):
            return ""
        return "".join(
            f"{p.sid} {p.user} {p.exe}\n"
            for p in elf.running.values()
            if p.pid == p.sid and (p.exe == "/bin/xsession" or p.tty)
        )

    f.virtual("/proc/sessions", sessions)

    def grants():
        from kernel import elf

        return "".join(
            f"{p.pid} {p.xservice.app}\n"
            for p in elf.running.values()
            if getattr(getattr(p, "xservice", None), "authorized", False)
        )

    f.virtual("/proc/pyadmin", grants)
    f.virtual("/proc/netinfo", virtnet.report)
    providers = {
        "version": lambda: "PyOS " + pyhal.VERSION + " x86_64\n",
        "cpuinfo": lambda: "vendor "
        + pyhal.vendor()
        + " features "
        + str(pyhal.features())
        + " active CPUs %d\n" % len(pyhal.cpu_info())
        + "".join("cpu%d user ticks %d\n" % (i, t) for i, t in enumerate(pyhal.cpu_info())),
        "interrupts": r.interrupts.report,
        "devices": lambda: "".join(
            "%s %s %s %s\n" % (d.name, d.kind, d.driver or "-", d.state) for d in r.devices.values()
        ),
        "partitions": lambda: "".join(
            "%s %d sectors x %d %s\n" % (k, d.count, d.sector, d.table or getattr(d, "kind", ""))
            for k, d in f.disks.items()
        ),
        "mounts": lambda: mount_report(f),
        "filesystems": lambda: "ramfs\ndevfs\nsysfs\nprocfs\nfat32\next2\nsystemfs\n",
        "dma": lambda: "".join(
            "%s %x %d\n" % (o, a, b - a) for o, k, a, b, _ in r.resources.items if k == "dma"
        ),
        "blockcache": lambda: "".join(
            "%s bytes=%d hits=%d misses=%d evicted=%d\n"
            % (d.name, len(d.cache) * d.sector, d.hits, d.misses, d.evictions)
            for d in f.disks.values()
            if not d.parent
        ),
        "diskstats": lambda: "".join(
            "%s reads=%d writes=%d errors=%d\n" % (d.name, d.reads, d.writes, d.errors)
            for d in f.disks.values()
            if not d.parent
        ),
    }
    for key, fn in providers.items():
        f.virtual("/proc/" + key, fn)
