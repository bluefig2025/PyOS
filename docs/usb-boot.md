# USB live media

The published ISO is also the raw USB image. The EFI boot partition exists for firmware. The main application store is ISO9660. A file copy to an existing thumb drive does not reproduce the partition table or boot metadata.

Test without attaching a real drive first.

~~~sh
xorriso -indev dist/PyOS-26.0-x86_64.iso -report_el_torito plain -report_system_area plain
PYOS_MENU=1 python3 tools/run.py --usb --offline
python3 tests/desktop/live_iso.py
~~~

The emulator presents a read-only USB mass-storage device and a keyboard and mouse directly on xHCI. The guest has no emulated PS/2 controller in that test. Firmware starts the loader. In demand mode the native xHCI driver then matches the EFI index to ISO9660 and issues read-only bulk transfers. Full RAM mode requires native USB only for input. Direct root-port devices are the best first test. Hub enumeration, alternate configurations, composite input and hotplug recovery are limited.

For actual hardware follow [Chromebook testing](chromebook-boot.md) and the [support matrix](hardware-compatibility.md). Keep the stick connected through shutdown even when testing RAM boot.
