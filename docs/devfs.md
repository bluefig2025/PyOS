# DevFS

`/dev` is a sealed namespace populated after probing. Use [descriptor I/O](file-descriptors.md) to access its endpoints. Reading a path as an ordinary VFS text file returns a description or an empty string. The namespace itself is never writable.

| Node | Descriptor behavior |
|---|---|
| `null`, `zero` | EOF or zero-filled reads, discard writes |
| `console`, `tty0` | Text console output and key reads when interactive input is available |
| `ttyS0` | COM1, one polled byte or empty result, text output |
| `input/event0`, `input/event1` | Latest keyboard and mouse sample exposed by the input path. Mouse requires a detected auxiliary device. |
| `fb0` | Read-only framebuffer bytes when GOP is present |
| `vd…`, `sd…` | Seekable read-only disk or partition bytes. Raw user writes are disabled even for writable mounts. |

`fd.ioctl(number, request)` accepts 0 for endpoint name, 1 for block capacity in bytes, 2 for logical sector size, 3 for framebuffer properties and 4 for input properties, as applicable. Input snapshots are neither queues nor Linux evdev structures. There is no PTY line discipline.

Control 5 returns a stable endpoint ID for a fixed topology. Character devices use `char/<node>`. Block IDs use `pci/<BDF>/<driver>` with `/portN` for SATA and `/partN` for partitions. `/sys/class/block/<name>/id` exposes the same value. Changing the attachment slot changes this ID. Use GPT PARTUUID for media identity independent of the attachment.
