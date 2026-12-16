def mount_report(f):
    return "".join(
        "%s %s %s %s\n"
        % ("/dev/" + v.disk.name if hasattr(v, "disk") else v.kind, p, v.kind, "ro" if v.ro else "rw")
        for p, v in f.mounts.items()
    )


def install(c):
    import pyhal

    f, r = c.fs, c.hw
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
        "filesystems": lambda: "ramfs\ndevfs\nsysfs\nprocfs\nfat32\n",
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
