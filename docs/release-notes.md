# PyOS 0.3.0 · Hardware and Unix Foundation

This release adds persistent home directories to the independent x86-64 UEFI desktop. The boot image stays read-only. Use QEMU Q35 with one CPU and 512 MiB of memory.

## First launch

Extract the complete Windows release ZIP. Install QEMU with SDL and EDK2. Run `.\Launch-PyOS.bat --create-data` once in PowerShell to create `data\home.img`. Later launches reuse it. On Debian run `python3 tools/data_disk.py` once and `python3 tools/run.py --data-disk data/home.img` to boot. With no data disk the desktop and shell use RAM.

Save documents under `/home/user`. Verify the mount with `mount` and use `shutdown` or System → Shut down before closing the VM. Back up the data image while the VM is off. Never share a writable image between VMs.

## Changes

- PyDriver records ownership and probe failures. PyACPI and PyPCI discover firmware tables, PCI functions and bridges. Q35 can use IOAPIC and AHCI MSI.
- VirtIO Block and SATA AHCI transfer sectors via DMA. PyBlock supports read-only disks, a small write-through cache, flush and bounded partition devices.
- PyFS mounts FAT32, DevFS, SysFS and ProcFS over a RAM root. PyShell supports file redirection, sequential pipelines, Python scripts and storage administration.
- PyDisk displays real controllers and volumes and can mount them read-only. PyFiles and PyEdit use mounted storage. PySettings and hostname changes can survive a restart. PyTop reports device activity.

## Boundaries

Tested in QEMU. Use only trusted code and disposable or backed-up virtual media. One privileged interpreter runs applications. The FAT driver limits files and individual FAT copies to 4 MiB each. It supports printable ASCII names and has no journal. Power loss can corrupt a volume. There is no physical installation, networking, multiprocess isolation or POSIX ABI.
