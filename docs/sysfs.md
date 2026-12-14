# SysFS

PyInit publishes virtual read-only files backed by the registry, hardware records and mount table. The namespace is constructed once. Provider functions fetch values when read.

| Path under `/sys` | Contents |
|---|---|
| `bus/pci/devices/<BDF>` | Vendor, device, revision, six-digit class, BAR bases, capabilities, legacy IRQ and binding |
| `bus/pci/drivers` | Built-in PCI drivers and bound functions |
| `devices/<name>` | Parent, state, driver and diagnostic |
| `drivers` | Platform and storage driver membership |
| `class/block/<name>` | Size in sectors, logical and physical widths, read-only flag, mount, driver and error count |
| `class/input`, `class/graphics` | Platform adapter state |
| `firmware/acpi` | Validated table information and parse errors |
| `kernel/resources`, `kernel/memmap` | Claimed intervals and original UEFI map |
| `kernel/timing` | PCI scan, driver startup and current uptime in PIT milliseconds |

Use `ls /sys/bus/pci/devices` before choosing a function name. For example, `cat /sys/bus/pci/devices/00:1f.2/class` returns `010601` on the tested Q35. There are no writable bind, unbind or power controls.

Block attributes also expose `id` for a topology-stable identifier and `removable` from ATA IDENTIFY where available. `None` means the transport did not report a removable flag.
