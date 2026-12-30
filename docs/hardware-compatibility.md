# Hardware compatibility

Evidence comes from software tests and the owner's Acer Chromebook 315. The exact model suffix, active timer and physical X session remain unconfirmed.

| Component | Evidence | Limits |
|---|---|---|
| x86-64 UEFI | Q35 with OVMF on KVM and TCG, Windows QEMU with EDK2. Acer Chromebook 315 reached the classic desktop | Contiguous low-memory allocation and unsigned image. Kernel relocation verified in OVMF |
| CPU and interrupts | CPUID, MADT, xAPIC, PIC and periodic local APIC timer with QEMU PIT disabled | The x2APIC timer path is single-CPU and unverified. Hybrid topology, Intel N-series power states and platform-specific routing are unverified |
| Display | GOP RGB/BGR, software X.Org and QEMU Standard VGA mode changes | No native Intel display, power, acceleration or backlight driver. Safe mode requests 800×600 |
| USB | QEMU xHCI, direct bulk-only ISO reader and HID boot keyboard/mouse | Physical Intel controllers, hubs, composite interfaces, suspend and reconnect need testing |
| SATA and VirtIO | QEMU AHCI optical and data disks, VirtIO block and networking | Protected boots do not expose internal data disks |
| NVMe | QEMU namespace 1 read and bounds, named disposable fixture write/flush/re-read | Opt-in only, polled, no multipath or hotplug. No physical validation |
| SD and MMC | QEMU SDHCI, 64 MiB SD card read, geometry and write refusal | MMC identification path is experimental and unverified. No eMMC write, boot-partition access or RPMB operations |
| ACPI | Checksummed static tables, DSDT and SSDT inspection and literal hardware-ID hints | No AML interpreter. A literal ID does not prove presence, resources, routing or power state |
| Chromebook input | Owner confirmed the internal keyboard, Launcher key, touchscreen and touchpad. Xlib received simulated two-finger gestures in QEMU | Physical multitouch needs validation. Use `pyhardware --touch` to check mode and peak contact count |
| Power button | QEMU Q35 power events open the System menu in X and classic sessions | Physical short press previously powered off. Verify with `pyhardware --power`. Fixed ACPI PM1a I/O only, no AML or EC event driver |
| Chrome EC battery | Read-only LPC/eSPI map, battery panel, Qt Settings and power supply sysfs tested with simulated readings | Primary battery only. Physical readings require confirmation |
| Wireless | PCI candidates in Settings and `pyhardware --wifi`, with read-only ID registers on selected Intel controllers | No built-in WLAN association, authentication or radio firmware loading |
| USB networking | QEMU CDC-ECM, DHCP, gateway, DNS configuration and HTTP verified on a separate subnet | Direct connection at boot, one interface, no hubs, RNDIS or NCM. A Wi-Fi bridge handles its own wireless connection |
| Other peripherals | PCI and selected ACPI descriptors | GPIO, lid, audio and Bluetooth lack validated drivers. Follow [the protected test procedure](chromebook-boot.md) with existing compatible UEFI |

`pyhardware --pci` reports actual bindings, resources and failures. A listed controller may remain unbound. Follow [driver development](drivers.md) for emulated validation.
