import pyhal
from kernel.devices import Registry, Device
from kernel.dma import Pool
from kernel import acpi, pci


def setup(c):
    c.hw = r = Registry(c.log.log)
    flags, params, identity, size, entries, vendor, rev, fw, cpu, fbaddr = pyhal.boot_info()
    r.flags = flags
    r.usb = []
    r.touch = []
    c.fs.virtual("/proc/cmdline", lambda: params + "\n")
    c.fs.virtual("/proc/build", lambda: identity)
    if flags & 33:
        import sys

        for msg in (
            identity.strip(),
            "UEFI %s rev=%x fw=%x descriptors=%d CPU=%x" % (vendor, rev, fw, entries, cpu),
            "GOP %s at %x" % (pyhal.framebuffer(), fbaddr),
            "Boot options %s flags=%x archive=%d" % (params, flags, size),
            "Python " + sys.version,
        ):
            r.log("INFO", msg)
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
        r.interrupts = acpi.Interrupts(r.acpi, c.timer_source)
    except Exception as e:
        r.log("WARNING", "APIC " + str(e))
        r.interrupts = acpi.Interrupts({}, c.timer_source)
    r.log("INFO", r.interrupts.mode + " initialized")
    # PIT delivery can fail when changing from the PIC to the IOAPIC.
    # Verify it before AP startup and any scheduler idle waits.
    from kernel.boot import verify_timer
    verify_timer(c)
    from drivers.power_button import PowerButton

    r.power_button = PowerButton(pyhal)
    try:
        r.power_button.start(r)
        r.log("INFO", "Power button: " + r.power_button.state)
    except (ValueError, OSError) as err:
        r.resources.release("power-button")
        r.log("WARNING", "Power button: " + str(err))
    if c.timer_source == "PIT":
        platform("pit", "timer", 64, 4, 0)
    else:
        if r.interrupts.timer == "PIT" and r.interrupts.mode == "IOAPIC":
            r.interrupts.mask(0, True)
        r.interrupts.timer = c.timer_source
        platform("lapic-timer", "timer", 0, 0, 51)
    if r.interrupts.mode == "IOAPIC" and not flags & 8:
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
    if flags & 128 and not flags & 131072:
        from drivers.rull_touch import Touch, candidate

        for d in r.pci:
            d.touch_device = candidate(d, r.acpi.get("i2c", ()))
        r.register(Touch)
    for d in r.pci:
        r.log("INFO", d.describe().strip())
    from drivers.virtblk import VirtBlock

    from drivers import virtnet

    c.commands["netinfo"] = virtnet.info
    r.register(virtnet.VirtNet)
    if not flags & 128:
        r.register(VirtBlock)
        if flags & (32768 | 65536):
            from drivers.sdhci import SDHost

            r.register(SDHost)
        if flags & 8192:
            from drivers.nvme import NVMe

            r.register(NVMe)
    from drivers.ahci import AHCI

    if flags & (2048 | 128) and not flags & 64:
        # A live USB boot has no reason to claim internal SATA controllers.
        from drivers.xhci import XHCI

        r.register(XHCI)
    if pyhal.app(7) != 2 and (not flags & 128 or pyhal.app(7) == 1):
        r.register(AHCI)
        if pyhal.app(7) == 1:
            from drivers.ide import IDE

            r.register(IDE)
    start = pyhal.ticks_ms()
    for d in r.pci:
        r.bind(d)
        if not d.instance or d.state != "ACTIVE":
            continue
        r.log("INFO", d.name + " bound " + d.driver)
        if getattr(d.instance, "optical", None):
            from kernel import elf

            if elf.optical:
                continue
            try:
                elf.optical = d.instance.optical
                elf.archive()
            except (OSError, ValueError) as err:
                elf.optical = None
                r.log("WARNING", "ISO application directory: " + str(err))
            else:
                c.fs.virtual("/proc/iso", elf.optical.report)
                r.log("INFO", elf.optical.report().strip())
        if flags & 128:
            continue
        for disk in d.instance.disks:
            prefix = "vd" if d.driver == "virtio-blk" else "sd"
            disk.name = prefix + chr(97 + sum(1 for k in r.disks if k.startswith(prefix)))
            if d.driver == "sdhci":
                disk.name = "mmcblk%d" % sum(k.startswith("mmcblk") for k in r.disks)
            if d.driver == "nvme":
                disk.name = "nvme%dn1" % sum(k.startswith("nvme") for k in r.disks)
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
    from drivers.chrome_battery import Battery
    from drivers.wireless import inventory

    r.battery = Battery(pyhal, r)
    r.wifi = inventory(r.pci, pyhal, r.resources)
    if r.battery.version or flags & 32:
        r.log("INFO", "Battery " + str(r.battery.read()))
    if r.wifi:
        r.log("INFO", "Wireless PCI candidates " + str(r.wifi))
