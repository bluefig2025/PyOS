# PyFS mount routing

`kernel.vfs.VFS` stores a mapping from absolute paths to volume objects. The root is RAMFS. PyInit creates the hierarchy and mounts provider-backed DevFS, SysFS and ProcFS. When ready, it seals their namespace read-only. The optional FAT32 home overlays the RAM home. A volume owns its nodes and filesystem metadata.

A request resolves a string against the active working directory, removes repeated separators, `.` and `..` without escaping root, then selects the longest matching whole-component mount. `/mnt/a` cannot capture `/mnt/ab`. Providers receive a volume-local absolute path. Input paths are limited to 256 characters and reject NUL. A nested mount must have an existing directory and cannot cover another mount.

Volumes implement node, listdir, mkdir, readbytes, writebytes, text read/write, remove, sync and capacity. Node attributes and provider data back `stat`. Binary copies preserve bytes. File moves copy, synchronize the destination and then remove the source. Failed removal may leave two copies. Same-volume FAT aliases are checked before copying. Moves do not provide atomic rename or directory-tree relocation.

Open text handles, descriptor descriptions, editor documents and terminal directories retain paths. Unmount checks references, current directory and nested mounts. A disk flush failure prevents normal unmount. During power transition PyCoreutils blocks further VFS changes, synchronizes volumes and disks, stops engines, then calls the platform operation. A failure is logged and interrupts shutdown. The single kernel context has no asynchronous writeback thread.
