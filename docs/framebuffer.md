# Framebuffer backend

`boot/uefi/main.c` reads QEMU fw_cfg `opt/pyos`. The launcher writes G or T
followed by a resolution, for example `G1280x720`. The default request is
1024×768. The loader tries the request, then 1024×768, 800×600, 1280×800,
1280×720 and 1920×1080 via GOP QueryMode and SetMode. It inspects the actual
mode after selection. No calls to GOP are made after ExitBootServices.

The [boot record](boot-process.md) retains the physical base, byte size, visible
dimensions, pixels per scanline and direct format. Limits include a 4 GiB address
ceiling, stride at least width and at most 16,384, and height at most 8,192.
A widened stride × height × 4 must fit the reported allocation. An unusable
framebuffer produces width zero in `pyhal.framebuffer()` and leaves serial available.
The desktop requires at least 800×600. Failed session setup returns to text with
a serial diagnostic where the kernel remains operational.

Each surface owns `4 * width * height` bytes in a GC-managed bytearray, with
packed 0x00RRGGBB words. `runtime/ports/pyos/pixels.h` borrows buffers for one
call, checks coordinate ranges, alignment, row spans and write permission, and
retains no pointer. Rectangle fills, overlap-safe same-surface scroll copies
and glyph coverage blending run in native loops. For presentation the source
stride is the visible width and the destination stride comes from firmware.
GOP format 1 permits BGR row copies. Format 0 requires exchanging red and blue.
The QEMU reference capture exercised BGR. No GPU or vertical sync is used.

During graphical ownership, `Console.write` still sends COM1 output and skips
framebuffer text. On session teardown the console clears and resumes drawing.
All code shares privilege. A program calling PyHAL directly can bypass the
ownership convention.
