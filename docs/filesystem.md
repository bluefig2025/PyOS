# RAM virtual filesystem

`kernel.vfs.VFS` stores text-file/directory nodes by normalized absolute path.
Absolute and cwd-relative paths support `.`/`..`, repeated slashes, root clamping,
and a 256-character path limit. Empty/NUL paths fail. Parents must exist and be
directories; invalid reads, types, deletion and nonempty rmdir raise errors.
The active cwd cannot be removed. `cp` and `mv` currently operate on text files,
not directory trees; self-move is a validated no-op.

Initial directories: `/bin`, `/dev`, `/etc`, `/home/user`, `/proc`, `/sys`, `/tmp`,
`/usr/bin`, `/usr/lib`. Utilities live in the command registry rather than fake
executable files. `/dev` is reserved for future device nodes; this version does
not pretend to implement character-device files. `/etc/hostname` and an example
`/home/user/hello.py` are real RAM files.

Live read-only providers: `/proc/meminfo`, `/proc/uptime`, `/proc/tasks`,
`/sys/version`, `/sys/architecture`. Every read computes actual state, and VFS
operations cannot write/remove provider nodes. Metadata includes path, directory
flag, text length and read-only provider status; ownership, timestamps, permissions
and persistent inode identifiers are not implemented.

Text handles implement `read(size)`, `write(text)`, `close`, and context management;
modes are `r`, `w`, `a`. Closed handles reject I/O. There are no byte streams,
seek, symlinks, hardlinks, POSIX file descriptors, atomic directory rename or disk
mounts. The native source importer calls VFS read/stat hooks synchronously; Python
modules can be written under `/home/user` or `/usr/lib` and imported normally.

All contents disappear after reboot. The FAT32 ESP is used by firmware/loader only;
PyOS has no runtime block driver and cannot persist changes to it. Future persistent
backends should implement a node/handle interface and path-based mount dispatch,
keeping path normalization and shell behavior independent of storage hardware.
