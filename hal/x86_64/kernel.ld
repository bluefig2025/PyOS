ENTRY(kernel_entry)
SECTIONS {
 . = 0x4000000;
 .text : ALIGN(4096) { *(.text .text.*) }
 .rodata : ALIGN(4096) { *(.rodata .rodata.*) }
 .panic_symbols : ALIGN(16) {
   panic_symbols = .;
   BYTE(0)
   . += 65535;
 }
 .data : ALIGN(4096) { *(.data .data.*) }
 .bss : ALIGN(4096) { *(.bss .bss.* COMMON) }
 /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
