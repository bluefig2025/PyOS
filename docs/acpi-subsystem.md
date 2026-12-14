# PyACPI

The EFI loader passes a configuration-table RSDP address through the [handoff](boot-process.md). `pyhal.firmware` bounds each copy to one allowed firmware memory descriptor below 4 GiB and at most 1 MiB. `kernel/acpi.py` verifies the original RSDP checksum and, for revision 2+, the extended length and checksum. It prefers XSDT where present and otherwise parses RSDT. Root entry alignment, table lengths and checksums are checked before use.

MADT supplies enabled local APIC IDs, local APIC address, IOAPIC ranges and ISA overrides. MCFG supplies aligned segment-zero ECAM ranges. FADT and HPET contribute the legacy PM1a control and HPET base for inspection. `/sys/firmware/acpi` exposes the decoded fields, table list and individual errors. Invalid root discovery is logged. An unusable interrupt layout retains PIC operation and absent ECAM permits conventional PCI configuration.

No AML interpreter, namespace enumeration, ACPI sleep or general power management is present. Shutdown still uses Q35 registers. Reference [ACPI 6.5 chapter 5](https://uefi.org/specs/ACPI/6.5/05_ACPI_Software_Programming_Model.html).
