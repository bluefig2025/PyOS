# Boot and handoff ABI

1. OVMF finds `EFI/BOOT/BOOTX64.EFI` on FAT or the ISO's El Torito EFI image.
2. The GNU-EFI startup relocates the loader; the loader initializes COM1 at 115200
   8N1 and opens `kernel.elf` through its own loaded-image device's filesystem.
3. It validates the ELF machine, header/segment limits and entry, reserves the
   kernel load range with `AllocateAddress`, zeroes it and reads load segments.
4. The loader reserves a stack, runtime heap and boot record. It reads the build identity, displays the [menu](uefi-boot.md) and loads an index or the full [RAM archive](ramboot.md). It checks the GOP layout and starts with a 128 KiB map buffer.
5. The loader may grow the buffer when firmware reports a larger map. After each successful map read it immediately attempts ExitBootServices. On a stale key it retries with a fresh map, for at most eight attempts.
6. With interrupts disabled, it selects its stack and calls the kernel. The kernel
   installs its own CR3, GDT, TSS with double-fault IST, and IDT, then enables IRQs.
7. CPython 3.13.5 starts with private TLS and a musl allocator, then imports the frozen Python
   kernel. Later filesystem imports can read source modules from the mounted VFS.

The [608-byte handoff](../hal/include/boot.h) preserves the original prefix through the trampoline and application address/length pair at offsets 128 and 136. The optical byte at 119 describes the live source. Flags and firmware revision start at 144. The rest holds 192 bytes for parameters, 160 bytes for build identity, the UTF-16 firmware vendor and a firmware build revision. Use the actual firmware descriptor stride to traverse the map. The required descriptor prefix is 40 bytes. Native tests reject overlap with a preloaded archive.

The kernel ELF must fit its linked 64–128 MiB interval. The framebuffer path supports direct 32-bit RGB/BGR modes. Unsupported modes leave the serial path. High physical framebuffer addresses remain unverified on hardware. Secure Boot signing is unavailable. See the [UEFI boot services specification](https://uefi.org/specs/UEFI/2.10/07_Services_Boot_Services.html) for the final map-key contract.
