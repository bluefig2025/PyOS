# Proposed milestones

These are architectural goals, not current functionality or release promises.

| Milestone | Work |
|---|---|
| 0.2.0 | Reclaimable physical allocator, finer mappings/guards, improved scheduling/APIs, process architecture research, more hardware drivers and PCI enumeration |
| 0.3.0 | Block abstraction, persistent storage/FAT32, package format, PyNano and PyTop |
| 0.4.0 | Process isolation, syscall architecture, restricted execution, IPC and PyPkg |
| 0.5.0 | Ethernet drivers, network stack, DHCP, DNS, sockets and PyNetwork |
| 0.6.0 | Graphics framework, mouse, windows, PyCompositor, PyDesktop, PyFiles, PyTerminal and PyEdit |

The next practical milestone is memory ownership/reclamation and guarded mappings,
followed by PCI discovery. Avoid increasing the application surface until resource
lifecycle and failure containment improve. Each milestone needs actual hardware
operations, tests and honest limitations before any capability is declared complete.
