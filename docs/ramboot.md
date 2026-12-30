# RAM boot

Menu entry 7 needs only the frozen interpreter, built-in drivers and PyShell. It is a practical fallback when no application archive can be used. A 768 MiB guest reached this mode in the recovery test.

Entry 3 and the Chromebook preset read the application archive before UEFI services terminate. For extracted media the loader first opens `APPS.BIN` on the same UEFI filesystem as `APPS.IDX`. This path skips block-device scanning. Keep both files from the same build. A file read failure triggers recovery.

If the file is absent, the loader looks for a PyOS volume on whole Block I/O media, validates the ISO9660 directory and bounds and matches the index against the EFI copy. This lookup may read volume descriptors on multiple firmware-visible devices. It performs no writes. Both paths read at most 1 MiB per request. Matching index bytes identify the layout and do not authenticate all payload data. Verify the whole image before boot.

The data and index share a contiguous allocation below 4 GiB. The allocator excludes the pack from general use. PyKernel checks the indexed extent total against the buffer and serves partial reads through the normal SystemFS interface. The runtime root stays in RAM. The live installer depends on the original live media and is unavailable in this mode.

Budget for the archive, page rounding and the kernel's existing allocations. The loader also checks for 1 GiB of remaining low conventional memory after allocating the archive. Total installed RAM alone is insufficient to predict success if firmware fragmented the address space. Test with 2816 MiB or more. A 1024 MiB full request fell back to a minimal console. An unsuitable device, insufficient contiguous space or a read failure also takes the recovery path. Do not remove media until you confirm the backend.

~~~sh
PYOS_BOOT_OPTIONS="ramboot=full nousb" python3 tools/run.py --iso
MEMORY=1024M PYOS_BOOT_OPTIONS="ramboot=full" python3 tools/run.py
~~~

Inspect `pyhardware --storage` for `"source": "RAM"`. The regression test ejects the emulated optical medium after the desktop appears, checks the drive is empty, then starts PyFiles. USB RAM tests also exercise PyTerminal, keyboard and pointer. These tests do not measure a physical USB controller.
