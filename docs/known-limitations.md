# Known limitations

- QEMU Q35/OVMF x86-64 with one to eight xAPIC CPUs is the tested hardware target. Secure
  Boot, physical machines, kernel ELF relocation, GOP bitmask/palette modes and
  framebuffers above 4 GiB are unsupported. The kernel must load at 64 MiB.
- The physical allocator tracks up to 256 conventional RAM ranges below 4 GiB.
  A new static process requires 2,593 contiguous pages. There is no swap. Firmware
  pages remain reserved and the boot map buffer is 128 KiB.
- [User processes](processes.md) require NX and run a static image or the bundled ELF launcher with private
  pages. The 32 slots include two protected drivers, each open window and
  completed jobs pending collection. Filesystem operations use a supervisor broker.
  User code can import guest Python files. The dynamic runtime supports compatible shared extensions and a fixed launcher.
- The supervisor retains broad RWX identity mappings. The shell, compositor, low-level transports and
  `kpython` share kernel privilege and a 64 MiB heap. A privileged callback can
  still stall desktop or kernel services. There is no account separation.
- Application events and device operations are serialized on the boot CPU. Independent jobs can run concurrently across CPUs. Interrupts continue to enqueue input.
  Ring overflow drops bytes. Bulk serial input can lose characters, especially
  when piped into Windows QEMU. Pace automated input and wait for the prompt.
- PIT-derived milliseconds have 10 ms resolution and divisor drift. The panel uses an initial UEFI
  clock reading with no subsequent synchronization or timezone adjustment. The [CPython port](runtime-port.md) supports floating point and true division.
- PyEdit accepts documents up to 60,000 UTF-8 bytes. User-mode requests and drawing lists must each fit in 64 KiB. Large folder listings and clipboard transfers can exceed this limit.
- The root filesystem is volatile. A marked FAT32 volume can persist `/home`. No Unix permissions, reliable timestamps, hardlinks, symlinks, directory-tree moves or atomic rename. The firmware ESP stays read-only.
- PS/2 translated Set 1 and ASCII only; no USB, international layouts, keyboard
  LEDs, Pause/PrintScreen sequence support or hotplug. Console line editing has a
  logical cursor but renders it at line end; wrapping/history redraw is basic.
- Shell pipelines use bounded sequential text buffers. Wildcards expand only the final path component. No POSIX job control, POSIX scripts, command substitution or assignment syntax. Interactive REPL block support is basic.
- Native diagnostics, imports' ordinary print and traceback output are serial
  only. In text mode PyShell also writes to GOP. During a graphical session PyCompositor owns GOP.
- Reset/poweroff are Q35 register mechanisms, not general ACPI discovery. Other
  platforms may reject shutdown; reset failure panics rather than claiming success.
- The [application runtime](application-runtime.md) offers a limited Linux syscall ABI, pip, Qt widgets and opt-in outbound IPv4. No persistent root, system package manager or audio.

These are explicit development-release boundaries. Future roadmap entries are
not implemented features. See the final report for the tested acceptance scope.

## Desktop boundaries and observed issues

- The 64 MiB supervisor arena includes surface buffers, documents and Python objects.
  Eight windows is the registry limit. Many large windows, large documents or
  undo histories can exhaust the heap earlier. There is no swap.
- Direct 32-bit CPU rendering with composited edges, shadows and icons, boot-time
  mode selection, fixed control sizes and printable ASCII font masks. There is no
  X11 protocol, GPU acceleration or vertical sync.
  Sustained frame rates depend on VM load. Individual timings have 10 ms granularity.
- The mouse uses three buttons without wheel negotiation. Input bursts can be
  lost before PyOS sees them. A single QMP batch of 24 key pairs delivered only
  eight in a diagnostic run. The paced six-pair batches in the stress test passed.
- The terminal uses PyShell with bounded scrollback, without a PTY or full ANSI
  emulation. Ctrl+C clears pending input or stops the foreground user process. Privileged commands can stall all windows.
  Use PyTerminal or text mode for interactive Python. Avoid blocking interactive
  commands on the desktop diagnostic serial channel.
- PyEdit provides plain text with bounded undo, no highlighting and no file
  conflict detection between windows. PyFiles requires Refresh for external
  changes. Clipboard contents are session-local. The calendar can show uptime.
  PyTop samples user-mode ticks. It cannot distinguish supervisor activity from idle time.
- The system shell is privileged, including the command backend used by PyTerminal. Built-in apps have specific service permissions. Guest loss of data,
  hangs or crashes remain possible. A short QEMU soak cannot establish long-term
  stability or physical hardware compatibility.

## Storage and hardware

- Only the tested Q35 topology is validated. PCI scans segment zero, depends on configured bridges and uses firmware BAR addresses. Static ACPI parsing excludes AML. MSI is limited to a single message per AHCI controller. No MSI-X, IOMMU, NVMe, USB, x2APIC or hotplug.
- One outstanding chain per VirtIO device or command per SATA port. AHCI supports up to six Q35 ports with LBA48 ATA disks, no ATAPI or NCQ. Synchronous operations can delay redraws. A transport timeout can require restarting the VM.
- GPT needs two valid mirrored copies. MBR support covers primary entries. FAT32 uses printable ASCII long names, a 4 MiB file limit, a 4 MiB per-table cap and a fixed 65,536-cluster traversal bound. No journaling or exhaustive corruption detection. Replacing a file needs temporary free clusters. Back up valuable data offline.
- Open references are path-based. Avoid manipulating a file under another case or short alias while it is open. Manual mounts do not opt into automatic preference storage. Each session has at most 64 descriptors.
- On this Windows host QEMU emitted an “Ignoring request for interrupt vector 0” warning during some accelerated starts. The graphical desktop still opened. Use `--tcg` if accelerated execution has problems.
