# AHCI SATA

The driver matches PCI class `010601` and uses BAR5. Q35's ICH9 AHCI controller exposes a 1 KiB register window and at most six implemented ports. BIOS ownership handoff runs where advertised. The driver sets AHCI enable, examines the implemented-port map and accepts active SATA links with an ATA signature. `sd` names are assigned to identified disks.

For each port it disables interrupts, stops the command and receive engines with deadlines, installs a DMA command list, received FIS and command table, clears pending status and restarts the engines. ATA IDENTIFY must advertise LBA48. Logical and physical sector geometry come from the identification words when valid.

Slot zero issues READ DMA EXT, WRITE DMA EXT or FLUSH CACHE EXT. A register host-to-device FIS supplies the LBA and count. One PRDT entry references at most 64 KiB. The driver checks outstanding commands and BUSY/DRQ, issues PxCI, polls with a deadline and checks interrupt status, task-file errors and transferred byte count. It stops the port on error. MSI can count completions on the IOAPIC configuration. Completion verification remains polled.

The tested controller is `8086:2922`. No NCQ, ATAPI access, port multipliers, hotplug, link recovery, large ABARs or physical controller qualification. Booting an ISO uses firmware before handoff. Use VirtIO for a hardware read-only test. Reference [Intel AHCI 1.3.1](https://www.intel.com/content/dam/www/public/us/en/documents/technical-specifications/serial-ata-ahci-spec-rev1-3-1.pdf).
