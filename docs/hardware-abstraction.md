# PyHAL interface

All `pyhal` APIs are **kernel privilege**. Applications currently can import them
because no isolation boundary exists. Future restricted APIs must not expose port
I/O or addresses. Proposed nested interfaces from the design brief are represented
by the following flat built-in API in this initial port:

| Function | Actual behavior |
|---|---|
| `VERSION` | String generated from repository `VERSION` |
| `vendor()` | CPUID vendor string |
| `features()` | Raw CPUID leaf 1 ECX/EDX bit fields |
| `ticks_ms()` | PIT IRQ counter times 10; monotonic since IRQ setup |
| `memory()` | Map RAM total, allocator available, post-bootstrap allocated bytes, GC heap capacity |
| `alloc_pages(n)` | Zeroed contiguous 4 KiB physical pages; positive count, MemoryError on exhaustion |
| `in8(port)`, `out8(port,value)` | Range-checked x86 port operations |
| `interrupt_mask(enabled)` | STI or CLI; unsafe for ordinary application use |
| `idle()` | HLT until the next enabled interrupt |
| `serial_read()` | Nonblocking UART byte or -1 |
| `keyboard_read()` | Next Set 1 byte or -1, skipping mouse data |
| `input_byte()` | Tagged controller byte or -1. Bit 8 marks auxiliary data |
| `input_info()` | Ring depth, lost bytes, mouse readiness and text boot flag |
| `gc_stats()` | Collection count, total and maximum PIT milliseconds |
| `pixels(dst,stride,x,y,w,h,color)` | Fill checked 32-bit buffer region. Substitute source buffer, pitch, sx and sy for color to blit |
| `mask(dst,stride,x,y,w,h,mask,pitch,sx,sy,rgb)` | Blend a clipped 8-bit coverage map into the destination |
| `present(back,x,y,w,h)` | Copy a backbuffer region with GOP stride and channel conversion |
| `framebuffer()` | Actual width, height, stride, GOP pixel format; width zero when unavailable |
| `fill(x,y,w,h,rgb)` | Bounded 32-bit rectangle fill; handles RGB/BGR conversion |
| `glyph(x,y,rows,fg,bg)` | Bounded 8x16 glyph from eight bitmap bytes |
| `scroll(rows,bg)` | Copies framebuffer rows respecting stride and fills exposed rows |
| `mount(read,stat,open)` | Registers rooted, synchronous VFS callbacks |
| `reboot()` | Q35 reset control register 0xcf9 |
| `shutdown()` | Q35 PM1 control at 0x604; reports error if power-off returns |
| `_test_fault(kind)` | Development-only deliberate divide/opcode/protection/page/double CPU fault |

`memory()` allocated count tracks page allocations after map initialization; boot
reservations and GC object allocations are separate. The architecture is fixed
at compile time to x86_64. CPUID fields are raw bits rather than invented feature
labels. `keyboard_read` atomically consumes the native IRQ ring with IRQ masking.

Native output remains available even without GOP. Python `Console.write` mirrors
serial and framebuffer while in text mode. In graphics mode the console uses serial only.
Shell application and REPL `print` route through it. Imports'
ordinary built-in `print` and native traceback printing currently use serial only.
Native panic diagnostics report vector/error/RIP/CR2 without requiring Python.
