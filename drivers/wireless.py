"""PCI wireless inventory. A device ID alone does not establish a link."""


def intel_info(d, hw, resources):
    """Read always-accessible CSRs only on already enabled Intel adapters."""
    if d.vendor != 0x8086 or d.product not in (0x54f0, 0x51f0, 0x2725, 0x272b):
        return {}
    kind, bar = d.bars.get(0, (None, 0))
    if not (d.command & 2) or kind != "mmio" or bar < 0x100000 or bar & 4095:
        return {"probe": "PCI memory disabled or BAR unavailable"}
    for cap, offset in d.caps:
        if cap == 1 and d.config(offset + 4, 2) & 3:
            return {"probe": "controller in low power state"}
    owner = "wifi-info-" + d.name
    try:
        resources.claim(owner, "mmio", bar, 4096)
        base = hw.iomap(bar, 4096)
        rev, rf, control = [hw.reg(base + off, 4) for off in (0x28, 0x9c, 0x24)]
        if rev in (0, 0xffffffff) or 0xffffffff in (rf, control):
            return {"probe": "unavailable"}
        return {"mac_rev": "%08x" % rev, "rf_id": "%08x" % rf,
                "rf_switch_bit": bool(control & 0x08000000)}
    except (OSError, ValueError) as err:
        return {"probe": str(err)}
    finally:
        resources.release(owner)


def inventory(devices, hw, resources):
    rows = []
    for d in devices:
        if d.code >> 8 not in (0x0280, 0x0d80):
            continue
        rows.append(dict(
            address=d.name, id="%04x:%04x" % (d.vendor, d.product),
            subsystem="%04x:%04x" % (d.subsystem & 65535, d.subsystem >> 16),
            revision="%02x" % d.rev, driver=d.driver, state=d.state,
            vendor={0x8086: "Intel", 0x14c3: "MediaTek", 0x10ec: "Realtek",
                    0x17cb: "Qualcomm", 0x14e4: "Broadcom"}.get(d.vendor, "Unknown"),
        ))
        if not d.driver:
            try:
                rows[-1].update(intel_info(d, hw, resources))
            except (ValueError, OSError) as exc:
                rows[-1]["probe"] = str(exc)
    return rows
