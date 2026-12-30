"""Read-only hardware snapshots and bounded PyKernel measurements."""

import json
import pyhal
from kernel import elf, processes, system


def touch_status(r):
    product, board = pyhal.board_info()
    result = {"system": product, "board": board}
    result["mode"] = "disabled" if r.flags & 131072 else (
        "protected probe" if r.flags & 128 else "inventory only"
    )
    result["acpi"] = ["%s %s @%02x" % (bus, hid, addr)
                      for bus, hid, addr, speed in r.acpi.get("i2c", ())
                      if bus in ("I2C1", "I2C5")][:8]
    result["ids"] = [hid for hid in r.acpi.get("literal_hid_hints", ())
                     if hid.startswith(("ELAN", "SYNA", "GTCH", "PNP0C50", "PNP0C51"))][:8]
    for d in r.pci:
        if d.name not in ("00:15.1", "00:19.1"):
            continue
        text = "%04x:%04x %s" % (d.vendor, d.product, d.state)
        if d.driver == "i2c-hid" and d.instance:
            device = d.instance
            text += " %s reports=%d %s peak=%d %s" % (
                device.hid, device.reports, device.mode, device.decoder.max_seen, device.last_error
            )
        result[d.name] = (text + " " + d.error).strip()
    return result


def hardware(c):
    r = c.hw
    flags, params, identity, size, entries, vendor, rev, fw, cpu, addr = pyhal.boot_info()
    family = (cpu >> 8) & 15
    model = (cpu >> 4) & 15
    if family in (6, 15):
        model |= (cpu >> 12) & 240
    if family == 15:
        family += (cpu >> 20) & 255
    pci = []
    labels = {
        0x0108: "NVM",
        0x0106: "SATA",
        0x0805: "SD host",
        0x0C03: "USB",
        0x0C80: "serial bus",
        0x0200: "Ethernet",
        0x0280: "network",
        0x0300: "display",
        0x0403: "audio",
    }
    for d in r.pci:
        code = getattr(d, "code", 0)
        pci.append(
            dict(
                address=d.name,
                id="%04x:%04x" % (d.vendor, d.product),
                code="%06x" % code,
                category=labels.get(code >> 8, "other"),
                driver=d.driver,
                state=d.state,
                error=d.error,
                bars=getattr(d, "bars", {}),
            )
        )
    return dict(
        firmware=dict(
            vendor=vendor,
            uefi=hex(rev),
            revision=fw,
            build=identity,
            memory_map_entries=entries,
            options=params,
            flags=flags,
        ),
        memory=dict(total_bytes=pyhal.memory()[0], free_bytes=pyhal.memory()[1]),
        cpu=dict(
            family=family,
            model=model,
            stepping=cpu & 15,
            vendor=pyhal.vendor(),
            signature=hex(cpu),
            features=pyhal.features(),
            online=len(pyhal.cpu_info()),
            interrupts=r.interrupts.mode,
        ),
        acpi=r.acpi,
        pci=pci,
        usb=r.usb,
        touch=touch_status(r),
        power=dict(button=r.power_button.state, presses=r.power_button.count),
        battery=r.battery.read(),
        wifi=r.wifi,
        interrupts=r.interrupts.report().splitlines(),
        storage=dict(
            protected=bool(flags & 128),
            payload_bytes=size,
            source="RAM"
            if flags & 512
            else "installed"
            if getattr(c.fs, "installed", False)
            else "ISO"
            if elf.optical
            else "kernel only",
            disks=c.fs.read("/proc/partitions"),
            mounts=c.fs.read("/proc/mounts"),
        ),
        input=dict(
            ps2_mouse=bool(pyhal.input_info()[2]),
            usb=[d for d in r.usb if d["interface"] in ("keyboard", "mouse")],
        ),
        graphics=dict(
            gop=hex(addr), geometry=pyhal.framebuffer(), desktop=bool(getattr(c, "desktop", None))
        ),
        resources=r.resources.report().splitlines(),
        errors=[line for line in c.log.entries if " WARNING " in line or " ERROR " in line][-24:],
    )


def perf(c, name):
    if name == "boot":
        return (
            c.boot_report
            + "\n".join(
                x
                for x in c.log.entries
                if any(
                    k in x
                    for k in (
                        "PyInit userspace",
                        "X.Org :0 root",
                        "PyDesktop interactive",
                        "Early userspace",
                    )
                )
            )
            + "\n"
        )
    if name == "graphics":
        return c.desktop.info() if getattr(c, "desktop", None) else "Text console\n"
    if name == "scheduler":
        threads = [t for p in elf.running.values() for t in p.threads]
        return (
            "passes=%d dispatches=%d syscall_traps=%d service_ms=%d max_pass_ms=%d "
            "overdue=%d max_late_ms=%d runnable=%d threads=%d\n"
            % (
                elf.passes,
                elf.dispatches,
                elf.calls,
                elf.service_ms,
                elf.max_pass,
                elf.overdue,
                elf.max_late,
                sum(not t.wait for t in threads),
                len(threads),
            )
            + c.fs.read("/proc/cpuinfo")
            + c.scheduler.report()
        )
    if name == "io":
        a = elf.optical or getattr(c.fs, "base_archive", None)
        detail = (
            a.report().replace(
                "ISO9660 APPS.BIN", "ext2 base.bin" if not elf.optical else "ISO9660 APPS.BIN"
            )
            + "media_ms=%d max_read_ms=%d\n" % (a.io_ms, a.slowest_ms)
            if hasattr(a, "report") and hasattr(a, "io_ms")
            else "No live optical cache\n"
        )
        return detail + c.fs.read("/proc/diskstats") + c.fs.read("/proc/blockcache")
    if name == "interrupts":
        return c.hw.interrupts.report()
    if name == "memory":
        return system.memory_report() + "GC runs=%d ms=%d max_ms=%d\n" % pyhal.gc_stats()
    if name == "processes":
        return processes.report()
    return "PID  USER_TICKS  SLICES  NAME (PIT samples, 10 ms)\n" + "".join(
        "%4d %10d %7d  %s\n" % (p[0], p[4], p[3], p[1])
        for p in sorted(pyhal.processes(), key=lambda p: -p[4])
    )


def install(c):
    c.boot_report = "PCI scan_ms=%d drivers_ms=%d\n" % (c.hw.scan_ms, c.hw.driver_ms) + c.log.read()
    names = "top boot scheduler graphics io interrupts memory processes".split()
    for name in names:
        c.fs.virtual("/proc/pyperf-" + name, lambda n=name: perf(c, n))
    c.fs.virtual("/proc/pyhardware", lambda: json.dumps(hardware(c)) + "\n")

    def hw(args, ctx):
        data = hardware(ctx)
        if len(args) == 2 and args[0] == "--save":
            from kernel.vfs import normalize

            path = normalize(args[1])
            if not path.startswith("/tmp/") or ctx.fs.exists(path):
                raise ValueError("choose a new /tmp/ file, then copy it to a mounted destination")
            ctx.fs.write(path, json.dumps(data) + "\n")
            return
        if args == ["--json"]:
            return ctx.stdout.write(json.dumps(data) + "\n")
        for n in args or ["--" + k for k in data]:
            if not n.startswith("--") or n[2:] not in data:
                raise ValueError("pyhardware --json or --" + " --".join(data))
            ctx.stdout.write(n[2:] + " " + json.dumps(data[n[2:]], indent=1) + "\n")

    samples = []

    def show(args, ctx):
        n = args[0] if args else "top"
        if len(args) > 1 or n not in names + ["record", "report"]:
            raise ValueError("pyperf " + "|".join(names + ["record", "report"]))
        if n == "record":
            samples.append(
                "t=%d ms\n" % pyhal.ticks_ms()
                + "".join(perf(ctx, k) for k in ("scheduler", "top", "io", "memory", "graphics"))[
                    :4096
                ]
            )
            del samples[:-8]
            return ctx.stdout.write("Recorded %d/8\n" % len(samples))
        ctx.stdout.write(
            ("".join(samples) or "Use pyperf record first\n") if n == "report" else perf(ctx, n)
        )

    c.commands.update(pyperf=show, pyhardware=hw)
    if c.hw.flags & 32:
        hw(["--firmware", "--cpu", "--usb", "--storage", "--errors"], c)
