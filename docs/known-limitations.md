# Known limitations

[Installed system guide](installed-system.md) · PyOS 26.0 now supports a writable ext2 root, PyInit as PID 1, service control, persistent logs and a signed local package repository. The live boot path still uses a RAM root.

- QEMU Q35/OVMF x86-64 with one to eight xAPIC CPUs is the tested hardware target. Secure
  Boot and GOP bitmask/palette modes are unsupported. The relocatable kernel
  requires a contiguous block below 4 GiB. An Acer Chromebook 315 reached the classic desktop.
  Physical timer recovery, the full X desktop and high-address GOP mappings
  remain unverified. See [USB boot limits](live-usb.md).
- The physical allocator tracks up to 256 conventional RAM ranges below 4 GiB.
  A new static process requires 2,593 contiguous pages. There is no swap. Firmware
  pages remain reserved and the boot map starts at 128 KiB and can grow on a firmware retry.
- [User processes](processes.md) require NX and run a static image or the bundled ELF launcher with private
  pages. The 64 slots include two protected drivers, each open window and
  completed jobs pending collection. Filesystem operations use a supervisor broker.
  User code can import guest Python files. The dynamic runtime supports compatible shared extensions and a fixed launcher.
- The supervisor retains broad RWX identity mappings. The shell, compositor, low-level transports and
  `kpython` share kernel privilege and a 64 MiB heap. A privileged callback can
  still stall desktop or kernel services. ELF credentials do not isolate the trusted admin console.
- Application events and device operations are serialized on the boot CPU. Independent jobs can run concurrently across CPUs. Interrupts continue to enqueue input.
  Ring overflow drops bytes. Bulk serial input can lose characters, especially
  when piped into Windows QEMU. Pace automated input and wait for the prompt.
- PIT-derived milliseconds have 10 ms resolution and divisor drift. The panel uses an initial UEFI
  clock reading with no subsequent synchronization or timezone adjustment. The [CPython port](runtime-port.md) supports floating point and true division.
- PyEdit accepts documents up to 60,000 UTF-8 bytes. User-mode requests and drawing lists must each fit in 64 KiB. Large folder listings and clipboard transfers can exceed this limit.
- The ISO supplies application files on demand. Writable live root paths are volatile. A marked FAT32 volume can persist `/home`. RAM files support mode bits and hard links. FAT32 has neither. RAM files enforce Unix permissions for guest apps and support symbolic links. FAT32 uses a fixed owner. The firmware ESP stays read-only.
- PS/2 and USB boot input use translated Set 1 and ASCII. No international layouts, keyboard
  LEDs, Pause/PrintScreen sequence support or hotplug. Console line editing has a
  logical cursor but renders it at line end; wrapping/history redraw is basic.
- Administrator PyShell pipelines use bounded sequential text buffers. Wildcards expand only the final path component. No POSIX job control, POSIX scripts, command substitution or assignment syntax. Interactive REPL block support is basic.
- Native diagnostics, imports' ordinary print and traceback output are serial
  only. In text mode PyShell also writes to GOP. During a graphical session PyCompositor owns GOP.
- Reset/poweroff are Q35 register mechanisms, not general ACPI discovery. Other
  platforms may reject shutdown; reset failure panics rather than claiming success.
- The [application runtime](application-runtime.md) offers a limited Linux syscall ABI, pip, Qt widgets and outbound IPv4 and IPv6 via QEMU user networking. The installed build adds an ext2 root and a local package manager. Audio remains unsupported.
- `python3t` is a separate free-threaded build. The kernel interpreter and regular PySide6 environment retain the GIL. Packages need compatible ABI tags, libraries and syscalls. Do not share compiled extensions between the two interpreters.
- Live [resolution changes](x-desktop.md#screen-resolution) require QEMU Standard VGA with a supported 32-bit startup mode. Other displays stay at their firmware resolution. PyWM uses a single screen with software GLX. Remote X TCP service and GPU drivers are unavailable. X clients can interact with other clients on the display.
- SysV shared memory allows up to sixteen 8 MiB segments. The local socket implementation handles streams. Descriptor passing, full POSIX job control, real-time signal queues and some termios flags remain incomplete. Signal handlers receive a limited context. Process trees end with their owning application. See [the validation record](unix-validation.md).

These are explicit development-release boundaries. Future roadmap entries are
not implemented features. See the final report for the tested acceptance scope.

## Desktop boundaries and observed issues

- The 64 MiB supervisor arena includes surface buffers, documents and Python objects.
  The legacy bridge allows eight windows. X windows consume process and server memory. Many large windows, large documents or
  undo histories can exhaust the heap earlier. There is no swap.
- Direct 32-bit CPU rendering with composited edges, shadows and icons, boot-time
  mode selection, fixed control sizes and printable ASCII font masks. The default X.Org server owns the full screen. The nested preview remains available in legacy mode. There is no GPU acceleration or vertical sync.
  Sustained frame rates depend on VM load. Individual timings have 10 ms granularity.
- The mouse uses three buttons without wheel negotiation. Input bursts can be
  lost before PyOS sees them. A single QMP batch of 24 key pairs delivered only
  eight in a diagnostic run. The paced six-pair batches in the stress test passed.
- PyTerminal supports PTYs with plain text and bounded scrollback. Full ANSI terminal emulation, all job-control behavior, persistent accounts and authenticated logins remain open. See [X and Unix limitations](x-desktop.md).

- PyEdit provides plain text with bounded undo, no highlighting and no file
  conflict detection between windows. PyFiles requires Refresh for external
  changes. Clipboard contents are session-local. The calendar can show uptime.
  PyTop samples user-mode ticks. It cannot distinguish supervisor activity from idle time.
- The admin shell and legacy console are privileged. The Windows launcher runs X applications as guest root for testing. Use `--user` for UID 1000. Built-in apps have specific service permissions. Guest loss of data,
  hangs or crashes remain possible. A short QEMU soak cannot establish long-term
  stability or physical hardware compatibility.

## Storage and hardware

- PCI scans segment zero, depends on configured bridges and uses firmware BAR addresses. Static ACPI parsing excludes AML. USB live boot supports direct xHCI bulk-only storage and boot HID. Hubs, UAS and hotplug remain unsupported. See the [hardware matrix](hardware-compatibility.md) for experimental NVMe, SD and x2APIC support.
- One outstanding chain per VirtIO device or command per SATA port. AHCI supports up to six Q35 ports, LBA48 ATA disks and ATAPI optical reads. There is no NCQ. Synchronous operations can delay redraws. A transport timeout can require restarting the VM.
- GPT needs two valid mirrored copies. MBR support covers primary entries. FAT32 uses printable ASCII long names, a 4 MiB file limit, a 4 MiB per-table cap and a fixed 65,536-cluster traversal bound. No journaling or exhaustive corruption detection. Replacing a file needs temporary free clusters. Back up valuable data offline.
- Open references are path-based. Avoid manipulating a file under another case or short alias while it is open. Manual mounts do not opt into automatic preference storage. Each session has at most 64 descriptors.
- On this Windows host QEMU emitted an “Ignoring request for interrupt vector 0” warning during some accelerated starts. The graphical desktop still opened. Use `--tcg` if accelerated execution has problems.
