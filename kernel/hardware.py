import pyhal
from kernel.devices import Registry, Device
from kernel.dma import Pool
from kernel import acpi, pci


def setup(c):
    c.hw = r = Registry(c.log.log)
    r.bus("platform")
    r.bus("pci", "platform")
    r.bus("block", "pci")
    rsdp, base, size, fb, fbsize = pyhal.platform()
    r.resources.regions = []
    while True:
        region = pyhal.region(len(r.resources.regions))
        if region is None:
            break
        r.resources.regions.append(region)
    r.pool = Pool(r.resources, base, size)
    r.resources.claim("PyKernel", "reserved", base, size)

    def platform(name, kind, port, n, irq=None):
        d = r.add(Device(name, "platform", kind))
        d.state, d.driver = "ACTIVE", name
        if n:
            r.resources.claim(name, "port", port, n)
        if irq is not None:
            r.resources.claim(name, "irq", irq)

    platform("uart", "char", 1016, 8)
    platform("pit", "timer", 64, 4, 0)
    platform("kbd", "input", 96, 1, 1)
    r.resources.claim("kbd", "port", 100)
    if pyhal.input_info()[2]:
        platform("mouse", "input", 0, 0, 12)
    if fb:
        platform("gop", "display", 0, 0)
        r.resources.claim("gop", "mmio", fb, fbsize)
    r.resources.claim("pci", "port", 0xCF8, 8)
    r.acpi = {}
    r.pci = []
    r.disks = {}
    try:
        r.acpi = acpi.parse(pyhal.firmware, rsdp)
        for err in r.acpi["errors"]:
            r.log("WARNING", "ACPI " + err)
        r.log("INFO", "ACPI " + str(r.acpi))
    except Exception as err:
        r.log("ERROR", "ACPI " + str(err))
    try:
        if r.acpi.get("lapic"):
            r.resources.claim("lapic", "mmio", r.acpi["lapic"], 4096)
        for io, first in r.acpi.get("io", []):
            r.resources.claim("ioapic", "mmio", io, 4096)
        r.interrupts = acpi.Interrupts(r.acpi)
    except Exception as e:
        r.log("WARNING", "APIC " + str(e))
        r.interrupts = acpi.Interrupts({})
    r.log("INFO", r.interrupts.mode + " initialized")
    if r.interrupts.mode == "IOAPIC":
        for apic_id in r.acpi.get("cpus", []):
            if apic_id != r.interrupts.destination:
                pyhal.start_cpu(apic_id)
    r.log("INFO", "Scheduler CPUs online: %d" % len(pyhal.cpu_info()))
    start = pyhal.ticks_ms()
    from kernel import workers

    workers.start()
    c.stdout.keyboard = workers.ConsoleKeys()
    r.pci = pci.scan(r, r.acpi)
    r.scan_ms = pyhal.ticks_ms() - start
    for d in r.pci:
        r.log("INFO", d.describe().strip())
    from drivers.virtblk import VirtBlock

    from drivers import virtnet

    c.commands["netinfo"] = virtnet.info
    r.register(virtnet.VirtNet)
    r.register(VirtBlock)
    from drivers.ahci import AHCI

    r.register(AHCI)
    start = pyhal.ticks_ms()
    for d in r.pci:
        r.bind(d)
        if not d.instance or d.state != "ACTIVE":
            continue
        r.log("INFO", d.name + " bound " + d.driver)
        for disk in d.instance.disks:
            prefix = "vd" if d.driver == "virtio-blk" else "sd"
            disk.name = prefix + chr(97 + sum(1 for k in r.disks if k.startswith(prefix)))
            disk.identifier = "pci/" + d.name + "/" + d.driver
            if d.driver == "ahci":
                disk.identifier += "/port%d" % disk.controller.index
            disk.log = r.log
            r.disks[disk.name] = disk
            try:
                sig = disk.read_blocks(0)[510:512]
                r.log(
                    "INFO",
                    "%s %s %d x %d RO=%s signature=%s"
                    % (disk.name, d.driver, disk.count, disk.sector, disk.readonly, sig),
                )
            except Exception as err:
                r.log("ERROR", str(err))
    r.driver_ms = pyhal.ticks_ms() - start
