# A persistent PyOS home directory

The operating system and the data volume are separate. Store files in `/home/user` and check `mount` for `/home fat32 rw`. An ordinary RAM home looks similar but disappears at shutdown. PySettings shows which mode is active. **Never use a host device, your only copy of a disk, or the same writable image in two VMs.**

## Native Windows

Install QEMU for Windows with SDL and EDK2 in Program Files or on PATH. Keep `VERSION`, `Launch-PyOS.bat` and the tools and dist directories together. In this workspace use PowerShell.

```powershell
.\Launch-PyOS.bat --create-data
```

This creates a marked 80 MiB FAT32 volume at `data\home.img` using overwrite-disabled file creation and starts QEMU. It refuses an existing destination. After shutting down choose **one** launch per session.

```powershell
.\Launch-PyOS.bat
.\Launch-PyOS.bat --virtio --data "data\home.img"
.\Launch-PyOS.bat --ahci --data "data\home.img" --tcg
.\Launch-PyOS.bat --readonly --data "data\home.img"
.\Launch-PyOS.bat --resolution 1280x800
.\Launch-PyOS.bat --no-data --whpx
.\Launch-PyOS.bat --serial --tcg
```

Paths are relative to the launcher or absolute local file paths. Avoid commas, links and release media names. The launcher defaults to software emulation and a guest root desktop. Add `--user` for an ordinary session or `--whpx` for Windows acceleration. `--text` keeps the QEMU display, `--serial` uses COM1 on the console. The launcher uses a private firmware variables file. QEMU and firmware must be installed separately. No WSL or host Python is needed to run the prebuilt release.

## WSL Debian

```sh
python3 tools/data_disk.py data/home.img --layout gpt --disk-size 80
python3 tools/run.py --virtio-disk data/home.img
```

Creation is a one-time operation. `--data-disk` aliases `--virtio-disk`. For subsequent sessions use one of the following.

```sh
python3 tools/run.py --data-disk data/home.img
python3 tools/run.py --ahci-disk data/home.img
python3 tools/run.py --readonly-disk data/home.img --serial
ACCEL=tcg python3 tools/run.py --iso --data-disk data/home.img
python3 tools/run.py --text
```

WSL and Windows use separate local data paths. To open the Windows image in WSL after the Windows VM exits, specify its WSL path, for example `--data-disk /mnt/c/PyOS/data/home.img`. An OS rebuild does not regenerate that disk. The Windows batch file reuses a local home automatically. The Python launcher only attaches explicitly named disks. Both use raw images without snapshots. Use VirtIO for device-level read-only enforcement.

## Discovery and preferences

PyInit selects the first verified FAT32 volume labeled `PYOSDATA` with a `user` directory and this exact ASCII `PYOS.CFG`, including both LF terminators.

```text
PYOS-DATA-1
mount=/home
```

This is a selection marker anyone could make. Attach trusted media only. No arbitrary commands or paths are read from this file. Other disks remain unmounted. Missing or invalid media leave the RAM home available.

`/home/hostname` holds a 1–63 character name using letters, digits, dots and hyphens. `hostname lab1` changes it. `/home/desktop.conf` stores seven space-separated zero-based indices in display order. The defaults are `3 0 0 0 0 0 1`. Choice counts are 4 wallpapers (Twilight, Aurora, Solid, Flow), 3 solid colors, 2 themes, 3 pointer speeds, 2 cursor colors, 3 terminal palettes and 2 uptime states. Oversize files are ignored. Invalid choices fall back to defaults. Valid settings are reflected under `/etc` in RAM. Changes to supported settings write through to the selected home only when writable. Other applications can store their own documents or preferences under `/home/user`.

## Inspection and manual mounts

Run `lsblk`, `fdisk -l`, `blkid`, `mount` and `df`. Device names depend on enumeration. In PyDisk select a partition, then **Mount read-only** to inspect it under `/mnt/<name>`. For an unmounted volume, substitute its actual name in these shell commands.

```sh
mkdir /mnt/check
mount -r /dev/sda1 /mnt/check
ls /mnt/check
umount /mnt/check
```

Omit `-r` only for a trusted writable data partition. Manual mounts do not enable preference saving. Close editors and descriptors and leave the directory in all terminals before unmounting. An unmount hides the disk and reveals the RAM directory underneath. Reboot with the marked disk to restore automatic preferences.

## Shutdown and recovery

Use `sync`, then `shutdown` or the power menu. A reboot loses any RAM-only files. Forced window closure can lose writes. FAT32 has no journal. On trouble check `dmesg` and `/proc/diskstats`. Stop the VM, preserve the original, then inspect an offline copy. For the default template, `mtype -i data/home.img@@1048576 ::/PYOS.CFG` reads the marker. Filesystem checks must target the partition, as in [the test harness](storage-testing.md).
