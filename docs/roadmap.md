# Proposed roadmap

These are development goals following 0.3.0. None of the milestones below represents a completed release.

| Version | Proposed work |
|---|---|
| 0.4.0 · Unix kernel infrastructure | Separate address spaces, ring 3, syscall entry, memory protection, preemption, process IDs and lifecycle, ELF loading, independent Python runtimes, descriptor inheritance, concurrent pipes, signals, wait and initial native C ABI |
| 0.5.0 · Expanded hardware | NVMe, xHCI, USB enumeration, HID and mass storage, additional interrupt and ACPI paths, physical hardware tests |
| 0.6.0 · Networking | Device framework, VirtIO Network, E1000, Ethernet, ARP, IPv4, ICMP, UDP, TCP, DHCP, DNS and sockets |
| 0.7.0 · Unix userspace | Users, groups, permissions, authentication, services, process groups, sessions, TTYs, utilities, shell compatibility and a Unix-native persistent filesystem |
| 0.8.0 · Applications | PyPkg, signed repositories, installation, SDK, standard library, C library, software ports and broader Python compatibility |
| 0.9.0 · Hardware and installation | Installer, persistent root, graphics, audio, drivers, boot management and recovery tools |
| 1.0.0 | Stable independent general-purpose Unix-like operating system |

Start the next milestone by isolating one minimal userspace task, validating user buffers and moving descriptor operations across that boundary before expanding concurrency.
