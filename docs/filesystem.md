# PyFS

[Installed system guide](installed-system.md) · PyOS 26.0 now supports a writable ext2 root, PyInit as PID 1, service control, persistent logs and a signed local package repository. The live boot path still uses a RAM root.

The [mount table](vfs-architecture.md) routes text and binary operations. PyInit prepares a RAM root with `/bin /boot /dev /etc /home /lib /mnt /opt /proc /root /run /sbin /sys /tmp /usr /var`, including `/usr/bin /usr/lib /usr/include /usr/share /var/log /var/cache /var/lib`. The shell's built-ins do not need files under `/bin`.

Without attached storage, `/home/user/hello.py` is a RAM example. With a [marked FAT32 volume](persistent-storage-guide.md) the on-disk home covers the RAM directory. `/etc` holds the active configuration, with selected preferences mirrored to writable home storage. No root installation or automatic formatting occurs.

- [FAT32 driver and limitations](fat32-filesystem.md)
- [Block devices](block-device-api.md) and [partitions](partition-tables.md)
- [Descriptors](file-descriptors.md) and [DevFS](devfs.md)
- [System attributes](sysfs.md) and [kernel measurements](procfs.md)
