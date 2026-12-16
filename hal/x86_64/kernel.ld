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
 /* Keep the live page tables, descriptor tables and AP stacks mapped
    while restoring all other writable kernel sections on a warm start. */
 .platform : ALIGN(4096) { */hal.o(.data .data.*) }
 .data : ALIGN(16) { data_start = .; *(.data .data.*) data_end = .; }
 .platform_bss (NOLOAD) : ALIGN(4096) {
   */hal.o(.bss .bss.* COMMON)
   data_backup = .;
   . += SIZEOF(.data);
 }
 .bss (NOLOAD) : ALIGN(4096) {
   bss_start = .; *(.bss .bss.* COMMON) bss_end = .;
 }
 /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
