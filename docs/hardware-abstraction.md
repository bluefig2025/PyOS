# PyHAL interface

`pyhal` runs with kernel privileges. The built-in desktop and trusted
diagnostic commands can import it. The ring 3 runtime has its own
[process API](processes.md). Only supervisor code can call `spawn`,
`processes`, `process_control`, `process_line`, `pending`, `request`, `reply`,
`dispatch`, `start_cpu`, `cpu_info` and `user_ticks` directly.

| Function | Actual behavior |
|---|---|
| `VERSION` | String generated from repository `VERSION` |
| `vendor()` | CPUID vendor string |
| `features()` | Raw CPUID leaf 1 ECX/EDX bit fields |
| `ticks_ms()` | PIT IRQ counter times 10; monotonic since IRQ setup |
| `memory()` | Map RAM total, allocator available, post-bootstrap allocated bytes, supervisor arena capacity |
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
`pyhal.panic()` enters the native halt path. The `panic` shell command syncs
mounted filesystems before calling it. Fatal diagnostics use an embedded
monospace font and a symbol index from the linked kernel. Frame-pointer
walking stops at the bounds of the supervisor boot stack. Hardware exceptions
print the vector, error code, CR2 and saved registers. An uncaught supervisor
exception prints its full traceback on COM1 and as much of its final 4 KiB
as fits on screen. No window server calls are needed to print the diagnostics.

## Warm kernel restart

PyInit arms recovery only after the drivers stop their DMA queues and
disable active MSI. An interrupt on vector 50 moves each peer to the
kernel address space before it acknowledges and parks. The bootstrap CPU
checks its page table, allocator lock and peer acknowledgements. The
scheduler remains stopped. The bootstrap CPU sleeps between interrupts
while it checks PS/2 and COM1. Esc enters the permanent halt loop.

F5 resets the reserved boot stack and calls `kernel_entry` with the original
UEFI handoff. The linker separates live HAL state (including active page
tables, CPU tables and interrupt routes) from resettable data. The kernel
restores initialized globals from a cold-start snapshot, clears the other
globals and interpreter heap, reconstructs physical memory accounting and
starts the process scheduler again. Hardware discovery restarts secondary
CPUs with INIT/SIPI. No reset register or firmware service is used.

## Hardware interfaces in 0.3.0

`platform()` returns RSDP, DMA base and length, framebuffer base and length. `region(i)` returns a UEFI type, physical base and length until None. `firmware(address, size)` copies bounded firmware bytes. `port` and `reg` accept address, width and optional value. MMIO requires `iomap(base, size)`. `dma_copy(address, bytes_or_length)` and `fence()` provide arena transfer and ordering. `apic` performs the native interrupt handoff and `irqs(vector)` reads a native counter. `fb_read` bounds read-only framebuffer access. See [resources](hardware-resource-management.md) and [driver development](driver-development-guide.md).

`physical(address, length)` translates a numeric mapped span under the current identity map. It accepts non-null low 4 GiB spans or explicit high register windows. Translation does not confer ownership or imply usable RAM. `kernel.dma.Buffer` applies it only to the reserved pool.
