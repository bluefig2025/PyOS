# Unix-inspired interfaces

PyOS provides a hierarchical mount namespace, per-session descriptors, standard streams, shell exit codes and a subset of familiar commands. The shell launches [isolated, preemptible Python processes](processes.md). Built-in commands remain privileged. There is no Linux binary interface, fork, general signal handling, permission enforcement or POSIX conformance claim.

| Command | Supported behavior |
|---|---|
| `lspci [-n|-v]` | Numeric identity by default. Verbose mode includes BARs, capabilities, command/status, revision, pin and line. |
| `lsmod`, `modprobe` | List built-ins and bindings. Activation after boot returns an explicit unsupported diagnostic. |
| `lsblk`, `blkid`, `fdisk -l` | Disk geometry and state, filesystem signatures and primary partition inspection. No editor. |
| `mount [-r] /dev/name /path`, `umount /path` | Mount FAT32, optionally read-only. Bare `mount` lists volumes. |
| `df`, `du [path]`, `stat path`, `sync` | Capacity in KiB, recursive file byte sum, metadata and synchronous device flush |
| `find [path]`, `grep text [file]` | Tree traversal and literal line search |
| `head [-n N] [file]`, `tail [-n N] [file]`, `wc [file]` | Line selection or newline, word and byte counts |
| `hexdump path` | Up to 512 bytes through a descriptor |

```sh
echo "hello $USER" > /home/user/note
echo next >> /home/user/note
cat < /home/user/note | grep hello | wc
ls /dev
cat /proc/meminfo
ls /sys/bus/pci/devices
```

Pipelines buffer successive text stages, up to 1,048,576 characters per output and 1 MiB redirected input. No concurrent readers, writers or job control. A successful stage publishes its redirected file. Standard error stays on the original output. `*` and `?` expand the final unquoted path component. Registered commands take precedence over `.py` paths found through PATH. Scripts receive `argv` and the local `fd` table. See [PyShell](shell.md) and [descriptors](file-descriptors.md).
