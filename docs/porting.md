# Porting an application or device

For an application, start with a small Python or amd64 ELF example. Inventory the dynamic loader, libraries, plugins, expected filesystem tree, socket families and system calls. Prefer a narrowly scoped guest implementation of the missing interface. Preserve process boundaries and fail explicitly when a required capability is absent. Use [the ABI guide](syscalls.md) and [application examples](applications.md).

For a board, collect `pyhardware --json`, exact UEFI and CPU details, GOP geometry, ACPI table inventory, PCI class and BARs, input path and boot medium. Separate what firmware can read from what remains usable after firmware exits. Use the protected RAM profile to remove storage drivers from the first test. Move one device at a time into the normal path, with an emulator fixture or a verified disposable target.

A different architecture needs a new firmware entry, toolchain, ABI, page tables, interrupt and thread-switch code, bindings, native library set and validation. The current image targets amd64 only. See [driver integration](drivers.md) and [compatibility evidence](hardware-compatibility.md).
