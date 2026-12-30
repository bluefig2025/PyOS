# UEFI loader and boot menu

Use x86-64 UEFI. The ISO has a protective MBR, GPT EFI partition, El Torito UEFI boot catalog and ISO9660 filesystem. A legacy BIOS-only path is unavailable. The 64 MiB FAT32 EFI partition holds `EFI/BOOT/BOOTX64.EFI`, `kernel.elf`, `BUILD.TXT` and the optional `APPS.IDX`. Applications are stored in the separate `APPS.BIN` extent.

When UEFI reports a USB device path without a VM override, the menu waits for Enter on protected entry 4 (entry 7 for a text-only profile). Other interactive boots default to entry 1 after five seconds. Use arrows or a number to select an entry, **Enter** to start, **E** to edit its space-separated parameters and **Esc** to reset. Plus and minus adjust the countdown in one-second steps. Zero waits for input. Selection stops the timer. The default QEMU launch passes a mode through fw_cfg to skip the menu. Use `PYOS_MENU=1 python3 tools/run.py --iso` or `Launch-PyOS.bat --menu --no-data` for interactive testing.

The loader writes to the UEFI text console before disk access. Stages 01–03 identify entry, opening the volume and reading configuration. The menu precedes kernel access. Stages 04–06 open the kernel, map its segments and read the app index. Stage 07 loads the RAM archive when requested. Stages 08 and 09 prepare graphics and memory handoff. The last stage does not confirm kernel entry. Fatal checks print their operation and EFI status until the first exit attempt. Console services are unsafe after that point.

| Key | Mode | Operational effect |
|---|---|---|
| 1 | Normal | Live demand reads or existing installed root. On a graphical USB with a separate `APPS.BIN` at the root, use protected `ramboot=full` |
| 2 | Safe graphics | Prefer 800×600 GOP, plain background, no runtime mode switch |
| 3 | Load system into RAM | Full archive preload with disk protection |
| 4 | Chromebook compatibility | Safe graphics, inventory, verbose, single CPU, disk protection and full RAM preload |
| 5 | Text | PyShell without starting X |
| 6 | Verbose diagnostics | Firmware, CPU, device and storage details |
| 7 | Minimal RAM | Text recovery using only the frozen system |
| 8 | Installer | Graphical profile only. Opens the application. A separate disk choice and confirmation are still required |

No firmware settings or firmware write operation is offered. Minimal and core images request a text session. Run `cat /proc/cmdline` for the selected parameters, `pyhardware --firmware` for effective flags, and `pyhardware --storage` to verify the actual backend after fallback.

## Parameters

| Token | Effect |
|---|---|
| `verbose`, `hardware_probe` | Extra boot metadata and a structured device summary respectively |
| `text`, `safe_graphics` | Console session or conservative GOP session |
| `nosmp`, `maxcpus=1` | Skip secondary CPU startup |
| `nousb` | Skip native xHCI. Only suitable when another input path and storage source are available |
| `noautofs` | Skip automatic home-volume mounting during live storage discovery |
| `readonly` | Suppress normal block disk publication and home automount. RAM files remain writable |
| `ramboot=minimal` | Protected frozen console |
| `ramboot`, `ramboot=full` | Protected archive preload with minimal fallback |
| `chromebook` | Safe GOP, single CPU, verbose inventory and protection. Add `ramboot=full` for the default Chromebook menu preset |
| `notouch` | Skip the experimental protected-mode I²C input probe. Firmware and PCI inventory remain available through `pyhardware --touch` |
| `pad=basic` | Skip the Precision Touchpad mode request and use a single pointer |
| `nopowerbutton` | Skip ACPI power-button ownership and polling. Firmware can power off immediately |
| `installer` | Request the installer UI. Incompatible with text or protected modes |
| `nvme` | Opt in to read-only namespace 1 discovery without home automount |
| `sdcard`, `emmc` | Mutually exclusive experimental SD or MMC controller probe without home automount. Omit on Chromebook tests |

Unknown or conflicting tokens are rejected interactively. An invalid automated configuration selects protected text mode. The emulated NVMe write fixture is restricted to an automated test path. Avoid testing opt-in storage probes on personal devices.

The loader validates ELF headers and prefers the link address at 64 MiB for predictable debugging. If that range is unavailable, it asks firmware for a contiguous allocation below 4 GiB. It applies the static PIE kernel's symbol-free `R_X86_64_RELATIVE` records within the image and adjusts the entry point. Panic symbols use offsets from the running kernel. A legacy fixed kernel can boot only at its original address. Use a matched loader and kernel for a stage 05 retry.

The loader checks GOP layout and passes firmware identity, boot options, memory descriptors and media information in `boot_info`. It retries a changed memory-map key up to eight times and handles an undersized initial map. After successful `ExitBootServices` it switches stacks and enters PyKernel. No firmware disk service is used by the running kernel.
