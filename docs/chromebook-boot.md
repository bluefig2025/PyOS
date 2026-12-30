# Acer Chromebook 315 live USB testing

The original notes say CB315-7H. The owner confirmed that touch works under ChromeOS, so [Acer's CB315-7HT](https://www.acer.com/us-en/chromebooks/acer-chromebook-315-cb315-6h-cb315-6ht/pdp/NX.W1YAA.001) is a candidate. The exact variant remains unconfirmed. The [MrChromebox device table](https://docs.mrchromebox.tech/docs/supported-devices) associates both with RUKEN. [ChromiumOS's Ruken configuration](https://chromium.googlesource.com/chromiumos/project/+/main/nissa/ruken/sw_build_config/platform/chromeos-config/generated/project-config.json) uses the Google_Rull firmware ID.

## Current result and next test

PyOS 26.0 includes a read-only Chrome EC battery driver, PCI wireless diagnostics and USB CDC-ECM networking. Update all five files on the extracted stick as described below. Select **4** and open PyTerminal. Run `pyhardware --wifi --battery`. The report contains PCI vendor, device, subsystem and revision fields, plus battery data where supported. It does not request wireless credentials.

* **Battery** — Click the panel charge indicator to open Settings → Battery. Compare the percentage and charger state with the charger connected and disconnected, allowing five seconds for updates. The [Chrome EC memory map](https://github.com/coreboot/chrome-ec/blob/main/include/ec_commands.h) supplies the values. PyOS reads the primary battery without issuing charging commands. Unavailable fields remain unknown. See `/proc/battery` and `/sys/class/power_supply/{AC,BAT0}` for live values. Charge, current and voltage in sysfs use µAh, µA and µV.
* **Wireless** — [Rull firmware options](https://github.com/coreboot/coreboot/blob/main/src/mainboard/google/brya/variants/rull/overridetree.cb) include CNVi Wi-Fi 6E and PCIe Wi-Fi 7. The PCI class is a hint. On selected powered Intel devices PyOS also reads the hardware revision and radio ID from [controller registers](https://github.com/torvalds/linux/blob/master/drivers/net/wireless/intel/iwlwifi/iwl-csr.h). An unbound device cannot scan, authenticate or associate. PyOS does not load WLAN firmware yet.
* **USB networking** — A directly connected CDC-ECM bridge can provide a network already joined on the external device. Connect it before boot and use `cat /proc/netinfo` to check for a DHCP lease. PyOS prefers VirtIO when present. This path requires CDC-ECM and a DHCP server. RNDIS-only phones, USB hubs, hotplug and ordinary USB Wi-Fi dongles are outside this driver.

Tests use a simulated battery and QEMU's USB network device on a separate subnet. Physical battery readings and the bridge still need hardware validation.

## Input and power button regression checks

The owner confirmed the internal keyboard, Launcher key, touchscreen and touchpad work on the Acer Chromebook 315. The previous build powered off immediately on a power-button press. Multitouch and power-button handling still need a physical test.

Build `20261227T183134Z-e5c24ee00f` includes matching kernel, X window manager and Qt changes. Entry 1 preloads the archive when the loader detects an extracted graphical USB. Without the archive only the built-in desktop can start. For physical testing select **4** for single-CPU operation and safe graphics as well.

1. Move and tap with one finger. Try a two-finger tap on the desktop and two-finger scrolling over a long list in PyFiles. On X, horizontal scrolling also works in clients that accept it. Touch and release the screen.
2. Press **Launcher**, type **PyTerminal** and press Enter. Run `pyhardware --touch --power`. For the touchpad, `contact reports` and `peak=2` or greater indicate that the driver has seen simultaneous contacts. A mode request alone does not prove the device accepted it. Firmware product and board fields can be empty. A serial number is unnecessary.
3. Save all work first. If the report shows `ACPI fixed button`, briefly tap the power button once. Expect the System menu. Press Esc and check that the press counter increased. Physical firmware may still cut power. Holding the button can force power off independently of PyOS.
4. If gestures interfere with pointing, choose **4**, press **E** and append ` pad=basic` to the existing flags. Use ` notouch` to skip both I²C input devices or ` nopowerbutton` to skip the ACPI handoff for one boot. Retain the original parameters. Disabling handoff may restore immediate shutdown.

The driver checks literal ACPI resources against Intel controllers and device addresses from the [Rull board configuration](https://github.com/coreboot/coreboot/blob/main/src/mainboard/google/brya/variants/rull/overridetree.cb). The touchpad requests [Precision Touchpad mode](https://learn.microsoft.com/en-us/windows-hardware/design/component-guidelines/touchpad-configuration-collection) only for a dedicated Input Mode feature. Relative mouse reports lack finger coordinates. Touchscreen input remains single-contact. VM tests inject touch samples and exercise a real Xlib client.

The [ACPI fixed button](https://uefi.org/specs/ACPI/6.5/04_ACPI_Hardware_Specification.html) driver requests ownership using the [FADT handoff](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html) when required. The unlocked desktop polls the fixed event latch. Firmware-specific embedded-controller notifications, general AML methods and hardware overrides are outside this driver.

## Before preparing media

1. Confirm the machine already offers an x86-64 UEFI boot picker capable of starting this unsigned image. Stock verified boot cannot be assumed to support it. If no compatible UEFI path exists, stop. These instructions require no firmware flash, protection changes, developer-mode transition or installation.
2. Use a separate empty USB stick of at least 2 GB, a directly attached USB mouse and external power. Keep a USB keyboard available as a backup. USB hubs are unverified. Have a camera available for diagnostics.
3. Boot the image in QEMU first, select entry 4 and verify the protected preset. Compare the ISO digest with the build record. In PowerShell run `Get-FileHash .\dist\PyOS-26.0-x86_64.iso -Algorithm SHA256`.

## A frozen console with zero timestamps

An earlier physical photo showed PyKernel and the framebuffer running on the Intel CPU. The last message reported the development build and a 64 MiB runtime heap. All timestamps were zero. The next operation in that build waited indefinitely for a tick from the legacy programmable interval timer (PIT). QEMU with the PIT disabled reproduced the four lines and the hang. The reason the Chromebook did not deliver a tick is still unknown.

Build `20261227T173906Z-e6a6fb547b` checks for two interrupts with a bounded wait. The UEFI loader supplies a timing reference for systems without a usable CPU clock ratio. If the PIT does not advance, PyKernel calibrates a periodic local APIC timer and verifies it before using idle waits. It checks again after interrupt routing changes. A failed fallback produces a diagnostic instead of entering the recovery shell with a stopped clock.

Use the loader and kernel **together** as described below. Choose **4**, check for `chromebook ramboot=full` and press Enter. Look for `Hardware timer ticks advance using LAPIC`, `x2APIC` or `PIT`. A warning about a stalled timer followed by increasing timestamps means the fallback worked. If the system stops, photograph the last lines, including any warning. At a working shell, compare two readings of `cat /proc/interrupts`. The timer count should increase.

## Stage 05 and the kernel memory error

The CB315-7H reached the PyOS menu and stage 05 on a subsequent physical test. The message `Kernel pages / UEFI Not Found (0x800000000000000E)` came from the request for memory at 64 MiB. The loader had already opened the file and validated its ELF headers. Every menu entry used the same fixed address.

Build `20261227T172027Z-95f6744f77` introduced a position-independent kernel and a matching loader. When the preferred address is busy, look for `Kernel relocated`, then stage 06. The exact conflict on this machine is unknown. A VM test reproduced the same failure with one occupied page. The next physical photo reached the Python kernel.

## Updating an extracted USB

On a **dedicated extracted PyOS stick**, back up `EFI/BOOT/BOOTX64.EFI`, `kernel.elf`, `BUILD.TXT`, `APPS.IDX` and `APPS.BIN` to the PC. Open the new full ISO and copy these five files to the USB root, keeping the EFI subdirectories and replacing all five files together. Safely eject. Never replace files on an internal EFI partition, a multiboot drive or a third-party boot manager. For raw media, use the complete updated ISO on a spare stick instead.

Choose **4**, verify `chromebook ramboot=full`, and press Enter. If it stops, photograph the last stage, kernel base and any UEFI status. A failure to allocate below 4 GiB means the loader could not find a sufficiently large contiguous block.

## If EDK II stays on its splash screen

The first CB315-7H test of build `20261225T014803Z-3cdfc3efa2` used an extracted USB layout. The stick appeared in the boot picker. Selecting it left the EDK II splash visible. This does not establish whether control reached PyOS. The original menu came after loading the kernel, with failures sent to the serial port.

The first visible line is `PyOS 26.0 [01] UEFI entry`. It may quickly give way to the menu. If only the firmware splash remains, try the existing picker's **Boot from File** option if present. Select the USB volume and `EFI/BOOT/BOOTX64.EFI`. Record any firmware error or photograph the last visible line. If the USB volume cannot be identified, stop. A missing marker alone cannot distinguish a firmware launch failure from a console problem.

## Prepare a fresh stick manually

Writing a raw image erases the entire chosen device. Unplug unrelated removable drives. Use an image writer that offers raw or DD mode and verification. Select the ISO as the source. Confirm the **removable stick's model and capacity** twice before authorizing the write. If the target is ambiguous or the writer offers only file extraction, cancel. Never select an internal disk. Verify the write, decline any request to format unfamiliar partitions and safely eject the stick.

## Boot once without installing

1. With the Chromebook off, attach the prepared stick and external input. Open the **existing firmware's one-time boot picker** using its displayed key. Choose the UEFI entry matching the stick. Do not change the default boot order.
2. When the loader detects manual USB boot it waits with **4** selected. If a countdown appears, press **4** immediately. Check that Chromebook compatibility is selected, then press **Enter**. The preset uses `chromebook ramboot=full`. Leave the stick connected. Stage 07 reports archive progress every 64 MiB.
3. Expect verbose messages, one online CPU, firmware graphics and either the X desktop or a minimal text fallback. In PyTerminal or PyShell run `cat /proc/cmdline`, `pyhardware --firmware`, `pyhardware --storage`, `pyhardware --usb` and `cat /proc/partitions`. Confirm protection is true, no internal disks are exposed and the application source says RAM for a successful full preload.
4. Test pointer movement, keyboard input and a local file in PyFiles. Photograph the build ID, first failure and device report. Do not use the installer, mount internal volumes or run repair tools.
5. Use the power menu or `shutdown`. A real machine may remain halted if its power control is unsupported. Wait for activity to stop before powering off. Remove the stick while off and boot normally.

If the archive cannot load, use **7** for frozen text diagnostics. Only raw ISO media support native USB demand reads. On raw media, select **4**, press **E** and remove only ` ramboot=full`, retaining `chromebook`. If there is no usable external input or GOP, record the last marker and stop. Do not experiment with firmware protections. See [diagnostics](hardware-diagnostics.md).

## Record a result

Run `pyhardware --cpu --memory`, `pyhardware --pci --acpi` and `pyhardware --usb --input --graphics`. Check that the USB controller reports an active xHCI binding. Compare the reported GOP geometry to the visible desktop. In RAM mode try `python3 -c "print(6*7)"` and open PyFiles. For a later protected demand-mode test, check `cat /proc/iso` before and after opening a program. If storage access fails, use the normal entry 4 RAM preset on the next boot. Record the exact board, firmware vendor and revision, image build ID, active flags, last visible message, input behavior and power-off behavior. Keep internal devices unmounted throughout.
