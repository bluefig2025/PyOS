# PyOS 26.0 installed system

## Choose your boot mode

| Command in PowerShell | Boot device | Persistent state |
| --- | --- | --- |
| `.\Launch-PyOS.bat --installed` | Writable VirtIO disk, no CD | System, packages, accounts, logs and home on ext2 |
| `.\Launch-PyOS.bat --no-data` | Live ISO | Temporary session |
| `.\Launch-PyOS.bat` | Live ISO | Reuses a marked `data\home.img` if present |

Install Windows QEMU with EDK2 and SDL. Use `.\Launch-PyOS.bat --install-disk` to create a new, blank 1 GiB `data\installed.img` and boot the live installer media. Installation still requires the explicit steps below. The launcher refuses to create over an existing disk. Use `--installed` only after installation. Back up your disk while the VM is off. Running an installed disk will continue to show its original build after the live ISO changes.

Use **Power → Shut down** and wait for QEMU to exit. Add `--serial` for the trusted administrator shell in text mode. The Windows launcher selects a guest root desktop for testing. Add `--user` to start ordinary X applications instead. Never expose the privileged console to untrusted users.

On Debian in WSL, use the project directory and a dedicated local copy.

```sh
mkdir -p data
make installed
cp -n build/test-images/PyOS-26.0-installed.img data/installed.img
python3 tools/run.py --installed --virtio-disk data/installed.img
```

## Install from the live ISO

Only use a new, empty virtual disk. Never pass a physical drive. The installer scans the entire target for nonzero bytes and refuses occupied, partitioned, read-only and non-VirtIO targets. A failed installation may leave a partially written disk. Use a fresh file for another attempt.

```sh
python3 -c "with open('fresh.img','xb') as f: f.truncate(1024<<20)"
python3 tools/run.py --iso --virtio-disk fresh.img
```

Run `lsblk` in the administrator console. For the single disposable disk above, run `pyadmin pyinstaller /dev/vda` while the X desktop is open. Type the same device path in the confirmation box and click Install. The text installer command is `pyinstall /dev/vda --confirm-blank`. Wait for success, run `shutdown`, then start `python3 tools/run.py --installed --virtio-disk fresh.img`. Confirm `/dev/vda2 / ext2 rw` with `mount`.

## Boot, files and recovery

The installer writes primary and backup GPT tables, a 64 MiB EFI system partition and an ext2 system partition. The ESP contains the UEFI loader, kernel and a length-prefixed root selector in `apps.pack`. Early Python code discovers disks, resolves the selector by PARTUUID, validates the ext2 UUID in `/etc/fstab`, checks the archive index and changes the VFS root before launching PID 1. This is an internal VFS transition. There is no general pivot_root syscall.

The installed disk contains a writable `/sbin/init`, `/etc`, `/home`, `/opt` and `/var`. Base programs and libraries still come from an indexed, read-only application archive on ext2 at `/var/lib/pyos/base.bin`. A Linux mount shows the packed file. PyOS exposes its contents in the merged namespace. `/run` and `/tmp` use RAM. Device, process and system views are generated. Read `/proc/mounts` for current mounts. The installed mtab is a boot snapshot.

The six-column fstab parser supports the installed layout, defaults, ro, rw, sync, noauto and nofail within that layout. For optional additional ext2 mounts use mount units under `/mnt`. A missing or ambiguous root, unsupported configuration or init timeout leads to early recovery diagnostics. Inspect serial output first. Save an offline copy before using Linux recovery tools. The guest fsck.ext2 inspects metadata and does not repair it. ext2 has no journal and abrupt power loss can damage the disk. The live ISO remains a separate way to boot.

## Inspect and control the system

```sh
cat /proc/1/status
pyctl status
pyctl list-dependencies graphical.target
pyctl show network.service
pyjournal -b
pyjournal -u network.service
pyjournal -b -1 -u pyinit
pyjournal -k
pynetworkctl status
pyresolvectl status
pyloginctl list-sessions
pytimedatectl list-timezones
```

Run privileged commands at administrator PyShell. Try `pyctl restart network.service` and compare the PID. To enable the identity example run `pyctl enable identity.service`. Inspect definitions under `/usr/lib/pyinit/system`, place local units in `/etc/pyinit/system` and temporary overrides in `/run/pyinit/system`, then run `pyctl daemon-reload`. Later locations take priority and sorted .conf files in unit.d supply overrides. Unit names require their suffix. Use `pyctl set-default multi-user.target` for a console on the next boot or `pyctl set-default graphical.target` for X. The service manager runs in a separate process. Kernel bootstrap still owns the console, drivers, X session startup and power transition.

PyJournal keeps JSON lines under `/var/log/journal` on writable ext2 and `/run/log/journal` otherwise. It rotates at 128 KiB with three backups. Use `--list-boots`, `--disk-usage`, `-o json` or `-f`. Queries return a bounded recent window.

## Applications and packages

Open the System menu in X. The root session enables administrative controls in PyServices, PyPackages and PyUsers. In an ordinary desktop session, launch `pyadmin pyservices`, `pyadmin pypackages` or `pyadmin pyusers` at the trusted console. This authorizes that client for a limited set of operations. Setting a password for user enables the graphical prompt on the next desktop start. This gate does not secure the serial console or provide full multi-user session isolation.

```sh
pypkg update
pypkg search pynano
pypkg install pynano
pypkg verify pynano
pypkg list --installed
```

In PyTerminal run `nano /home/user/test.txt`, enter text, press Ctrl+O to save and Ctrl+X to exit. Reboot the installed disk and check the file and package list. PyNano is an original Python editor. The local repository uses an ephemeral build signing key. It has no remote upgrade service. Additional packages are pyhtop, pygrep, pyfindutils, pycoreutils and pywget.

## Build and test

Run `make` for live media, or `make installed` to create a test fixture under `build/test-images`. The latter runs the real installer on a new file, verifies a clone and checks any prior fixture against its own manifest before replacement. It needs QEMU, OVMF and gdisk.

Run `make test-ext2` for host interoperability and validation. Guest targets include `test-pyinit`, `test-system-tools`, `test-installer` and `test-login`. They use disposable images. The installed guest is experimental and targets QEMU Q35 with OVMF and VirtIO. Physical installation, repair, encryption, automatic migration and crash-safe upgrades are outside this build.
