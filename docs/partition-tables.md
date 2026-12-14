# Partition tables

`kernel/partitions.py` reads sector zero. An unsigned disk remains raw. A signed FAT32 volume may be mounted directly. The MBR parser checks four primary slots, boot flags, type, start, positive length, containment and pairwise overlap. Extended partition types are rejected. No EBR chains are followed.

A protective MBR must cover the disk from sector one, capped to its 32-bit length field. GPT revision 1 headers must point to each other at LBA 1 and the last sector. Both header CRC32 fields and both array CRC32 fields are verified. The usable interval must exclude the metadata. The two parsed headers must agree on usable bounds, disk GUID, entry width and array bytes.

Arrays are limited to 1,024 slots with power-of-two widths from 128 through 1,024 bytes. Nonempty entries expose type and unique GUIDs, inclusive bounds, attributes and a printable name. Unsupported name characters display as `?`. Bit 60 enforces partition read-only access. Invalid layouts yield no published child devices. No repair or interactive partition editor is included.

`fdisk -l` lists sector boundaries and labels, `lsblk` reports device state and `blkid` lists detected volumes. See [UEFI GPT format](https://uefi.org/specs/UEFI/2.10/05_GUID_Partition_Table_Format.html).
