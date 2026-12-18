# Boot and handoff ABI

1. OVMF finds `EFI/BOOT/BOOTX64.EFI` on FAT or the ISO's El Torito EFI image.
2. The GNU-EFI startup relocates the loader; the loader initializes COM1 at 115200
   8N1 and opens `kernel.elf` through its own loaded-image device's filesystem.
3. It validates the ELF machine, header/segment limits and entry, reserves the
   kernel load range with `AllocateAddress`, zeroes it and reads load segments.
4. It allocates LoaderData for the boot record, 1 MiB stack, 64 MiB runtime arena and
   128 KiB map buffer below 4 GiB. It requests a [GOP mode](framebuffer.md) and records the result.
5. It captures the final memory map and calls `ExitBootServices` using its key.
   On failure, it refreshes the map and retries up to eight times, without any
   intervening filesystem or other service calls. An oversized map buffer is a
   reported fatal error rather than a truncated map.
6. With interrupts disabled, it selects its stack and calls the kernel. The kernel
   installs its own CR3, GDT, TSS with double-fault IST, and IDT, then enables IRQs.
7. CPython 3.13.5 starts with private TLS and a musl allocator, then imports the frozen Python
   kernel. Later filesystem imports can read source modules from the mounted VFS.

`boot_info` is a 144-byte, naturally aligned, little-endian x64 record. Fields in
order: 64-bit magic `0x50594f53424f4f54`, map pointer, map byte size, descriptor
stride, framebuffer pointer and byte size; 32-bit width, height, stride and pixel
format; 64-bit heap pointer/size and stack pointer/size, followed by 64-bit text_only and RSDP fields.
Bytes 112–119 hold a 16-bit year and one byte each for month, day, hour,
minute, second and padding. Firmware `GetTime` runs before the final memory map.
Year zero indicates failure. Bytes 120–127 hold the physical address of a
firmware-reserved 4 KiB CPU startup page below 640 KiB. Zero disables AP startup. Bytes 128–143 hold the address and length of the optional application archive read before the final memory map. Both are zero when absent or skipped for lack of contiguous RAM. The map must be traversed
using descriptor stride, not `sizeof(memory_descriptor)`. The documented descriptor
prefix is 40 bytes. Static assertions and native tests enforce the structure sizes.

The fixed load interval is 64–128 MiB, chosen after OVMF rejected the original
16 MiB address as occupied. This release does not relocate the ELF dynamically.
Only GOP RGB/BGR 32-bit direct framebuffers below 4 GiB are supported; unavailable
or unsupported GOP modes retain a working serial console. Secure Boot signing
is not configured. See the [UEFI boot-services specification](https://uefi.org/specs/UEFI/2.10/07_Services_Boot_Services.html)
for the map-key and `ExitBootServices` contract.
