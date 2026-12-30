# Driver development

Start with `kernel/hardware.py` and `kernel/devices.py`. A PCI function provides a bus address, identifiers, class, configuration access, capabilities and decoded BARs. Match narrowly and claim the smallest resource range needed. Read the capability and version before assuming a register layout. `pyhardware --pci --resources` shows the result.

1. Register a class with `name`, `match(device)` and a constructor accepting the function and registry. Keep constructors side-effect free. The registry tracks unbound, probing, active and failed states.
2. In `start`, validate the BAR, claim it, use `pyhal.iomap`, and allocate aligned buffers through `kernel.dma.Buffer`. Validate every device-provided length and ring index. Keep ownership until DMA stops. Publish queue entries only after a memory fence.
3. Bound device waits by time and work. If initialization fails, stop safely or leave resources quarantined. Implement `stop` for detach and `quiesce` for shutdown. Reject detach during live I/O.
4. Publish storage through `kernel.block.Disk` with explicit capacity, sector size and read-only policy. Test a first block, last block, invalid range, multi-block transfer and timeout. A successful PCI match alone is insufficient.
5. Run `make test-hardware` with QEMU. Use known contents on fresh regular files. Never connect a host device. Preserve the pre-test and post-test hashes for protected cases.

## Current drivers

The xHCI driver negotiates ownership, resets the controller, provisions rings and scratchpads, validates descriptor structure, selects direct bulk-only storage or boot HID and reports actual VID/PID and port speed codes. ISO access uses bounded read-only SCSI commands with status and tag checks. A failed HID transfer releases cached input state. A stopped endpoint still requires recovery. Composite and hub handling remains incomplete.

The [NVMe driver](../drivers/nvme.py) uses 4 KiB DMA pages, bounded polled queues, command IDs and completion phases. It checks namespace format, supports aligned reads, and confines writes to a named, automated QEMU scratch fixture. Tests repeat reads after a flush and a fresh boot. See the [NVM Express base specification](https://nvmexpress.org/specification/nvm-express-base-specification/) and [NVM command set](https://nvmexpress.org/specification/nvm-command-set-specification/).

The [SDHCI driver](../drivers/sdhci.py) uses 3.3 V, identification-speed clocking, single-block PIO and a command allowlist. No data-write command is implemented. Tests cover an emulated SD card. The MMC path reads EXT_CSD and rejects non-user partitions and unsupported geometry. It has no physical validation. Reference the [SD Association simplified specifications](https://www.sdcard.org/downloads/pls/).

ACPI parses validated static tables and limits literal ID searches. Treat those hints as a starting point for investigation. An I²C device needs verified controller resources, pin configuration, power state, interrupts and a tested transport before binding a HID driver. GPIO and embedded-controller access remain out of scope for an unverified board.

## Interrupts and removal

Use the registry's interrupt controller and its register method for an established line. Claim a shared IRQ only when all handlers can disambiguate it. For PCI MSI use the controller's MSI allocation and matching disable operation. Acknowledge the device cause before unmasking. Keep work bounded and defer protocol processing to the poll path. Test a missing interrupt with a bounded wait. The current NVMe, SD and xHCI paths poll completion events.

During removal stop submissions, release pressed keys, mask new interrupts and drain or disable DMA before releasing memory. Leave a busy live controller attached. A timeout during shutdown must keep the allocation quarantined. Test a disconnect and reattach on disposable devices before enabling hotplug for a class.

Use `r.interrupts.register(irq, callback)` for a routed IRQ. For MSI, request the handle with `r.interrupts.msi(device, r.resources)` and retain it for `disable_msi`. Keep a polling fallback for unavailable routing. Use `r.resources.claim` before `pyhal.iomap` and `kernel.dma.Buffer` for transfers. For a new device, add an emulated regression similar to `tests/storage/nvme.py` or `tests/storage/sdcard.py`, then verify read-only behavior with a known disposable fixture.
