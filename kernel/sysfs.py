def install(c):
    import pyhal
    from kernel.devices import Device

    f, r = c.fs, c.hw
    for sub in (
        "bus",
        "bus/pci",
        "bus/pci/devices",
        "bus/pci/drivers",
        "class",
        "class/block",
        "class/input",
        "class/graphics",
        "firmware",
        "firmware/acpi",
        "kernel",
        "devices",
        "devices/system",
        "devices/system/cpu",
        "drivers",
    ):
        f.mkdir("/sys/" + sub)

    from drivers.chrome_battery import install as install_battery
    install_battery(f, r.battery)

    def cpu_list():
        count = len(pyhal.cpu_info())
        return ("0" if count == 1 else "0-%d" % (count - 1)) + "\n"

    for field in ("online", "present", "possible"):
        f.virtual("/sys/devices/system/cpu/" + field, cpu_list)

    def attrs(base, d, fields):
        f.mkdir(base)
        for key, attr in fields.items():
            f.virtual(base + "/" + key, lambda attr=attr: str(getattr(d, attr)) + "\n")

    for d in r.pci:
        path = "/sys/bus/pci/devices/" + d.name
        attrs(
            path,
            d,
            dict(
                vendor="vendor",
                device="product",
                revision="rev",
                driver="driver",
                resource="bars",
                irq="irq",
                caps="caps",
            ),
        )
        f.virtual(path + "/class", lambda d=d: "%06x\n" % d.code)
    for name in r.drivers:
        f.virtual(
            "/sys/bus/pci/drivers/" + name,
            lambda name=name: " ".join(d.name for d in r.pci if d.driver == name) + "\n",
        )
    for k, d in f.disks.items():
        attrs(
            "/sys/class/block/" + k,
            d,
            dict(
                id="identifier",
                removable="removable",
                size="count",
                logical_block_size="sector",
                physical_block_size="physical",
                readonly="readonly",
                driver="driver",
                mount="mount",
                errors="errors",
            ),
        )
        parent = (
            d.parent.name
            if d.parent
            else (d.controller.hba.d.name if d.driver == "ahci" else d.controller.d.name)
        )
        dev = r.add(Device(k, "block", "partition" if d.parent else "disk", parent))
        dev.driver = d.driver
        dev.state = "ACTIVE"
    for d in r.devices.values():
        attrs(
            "/sys/devices/" + d.name,
            d,
            dict(driver="driver", state="state", parent="parent", error="error"),
        )
        if d.kind in ("input", "display"):
            f.virtual(
                "/sys/class/" + ("input" if d.kind == "input" else "graphics") + "/" + d.name,
                lambda d=d: d.state + "\n",
            )
    for name in set([d.driver for d in r.devices.values() if d.driver] + list(r.drivers)):
        f.virtual(
            "/sys/drivers/" + name,
            lambda name=name: " ".join(d.name for d in r.devices.values() if d.driver == name) + "\n",
        )
    for k in r.acpi:
        f.virtual("/sys/firmware/acpi/" + k, lambda k=k: str(r.acpi[k]) + "\n")
    f.virtual("/sys/kernel/resources", r.resources.report)
    f.virtual(
        "/sys/kernel/memmap",
        lambda: "".join(
            "UEFI type=%d %x-%x\n" % (typ, a, a + n - 1) for typ, a, n in r.resources.regions
        ),
    )
    f.virtual(
        "/sys/kernel/timing",
        lambda: "pci_ms=%d drivers_ms=%d uptime_ms=%d\n" % (r.scan_ms, r.driver_ms, pyhal.ticks_ms()),
    )
