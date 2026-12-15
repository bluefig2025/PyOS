ENTRY(user_start)
SECTIONS {
 . = 0x400000000000;
 .text : { KEEP(*(.text.user_start)) *(.text .text.*) }
 . = 0x400000080000;
 .rodata : { *(.rodata .rodata.*) }
 . = 0x4000000c0000;
 .data : { *(.data .data.*) }
 .bss : { *(.bss .bss.* COMMON) }
 heap_start = ALIGN(16);
 ASSERT(heap_start < 0x4000000df000, "process image too large")
 /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
