# PyOS architecture

A full boot crosses three boundaries. The UEFI loader places the relocatable x86-64 kernel in low memory and supplies the physical map and GOP. The native HAL establishes its own CPU state and runs static CPython. PyKernel then launches user processes in separate address spaces. The entire stack runs without a host kernel in the guest.

| Component | Role |
|---|---|
| `boot/uefi` and `hal/include/boot.h` | Boot choices, ELF checks, optional media preload, final UEFI handoff |
| `hal/x86_64` | Native entry, memory, paging, traps, interrupts, SMP and panic output |
| `runtime/cpython` and `runtime/net` | Freestanding interpreter, musl port, restricted hardware operations and lwIP |
| `kernel` and `drivers` | Resource registry, cooperative supervisor tasks, native process dispatch, ELF loader, VFS, networking and device protocols |
| `userspace/pyinit` | Supervisor bootstrap plus a separate user-space PID 1 when the application archive is available |
| `desktop` and `runtime/apps` | Session manager, X.Org server, XCB clients, Qt, PyWM and scanout |
| `libraries` and `applications` | Python APIs, standalone user processes and classic fallback applications |

## Data flow

The live VFS joins RAM directories, procfs, sysfs, devfs and a read-only indexed system tree. ELF files and imports are read by offset from the ISO, the preloaded archive or the installed ext2 base. An optional marked FAT32 volume provides a separate home. See [storage](docs/storage-performance.md) and [installed mode](docs/installed-system.md).

The CPU timer preempts user execution. The supervisor handles system calls and cooperatively services hardware. Additional CPU lanes can run eligible application threads. Most kernel policy still executes serially. The supervisor and Python driver code remain trusted. [System calls](docs/syscalls.md) provide a subset of the Linux amd64 interface.

The X desktop uses a software X.Org framebuffer as the primary root. XDamage, MIT-SHM, cursor data and the display broker connect that root to GOP. [Graphics performance](docs/graphics-performance.md) describes the copy path. A supported guest application needs no direct framebuffer access.

The project deliberately reserves native code for CPU or ABI access, existing libraries and measured hot paths. Keep policy in readable Python where practical. See [contribution guidance](CONTRIBUTING.md).
