# PyPCI

`kernel/pci.py` scans segment zero from bus zero. It uses MCFG for mapped ECAM buses, otherwise configuration mechanism 1 at ports `0xcf8/0xcfc`. An ECAM function offset combines bus shifted by 20, slot by 15 and function by 12. Every access checks width, natural alignment and the 256 or 4096 byte boundary.

Function zero controls multifunction traversal. PCI bridges enqueue configured secondary buses, with a visited set. The scanner reads IDs, class/subclass/interface, revision, header, subsystem, command/status, legacy pin and line. It decodes I/O, 32-bit and paired 64-bit BAR addresses without moving or resizing firmware allocations. The two drivers select their own bounded register spans. Unused BAR lengths are unknown.

Capability traversal rejects invalid offsets, loops and truncated 64-bit BARs. PCIe functions with ECAM also have an extended list. `lspci -v` prints enumeration-time registers and present binding. The first boot log precedes binding. Use `/sys/bus/pci/devices` for per-function attributes. The test harness compares identities recursively against QMP `query-pci`. No bridge reconfiguration, multi-segment scan, hotplug or bus resource allocator is provided.
