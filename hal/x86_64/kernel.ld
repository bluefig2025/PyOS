ENTRY(kernel_entry)
SECTIONS {
 . = 0x4000000;
 kernel_base = .;
 .text : ALIGN(4096) { *(.text .text.*) }
 .rodata : ALIGN(4096) { *(.rodata .rodata.*) }
 .user : ALIGN(4096) { KEEP(*(.user)) }
 .panic_symbols : ALIGN(16) {
   panic_symbols = .;
   BYTE(0)
   . += 1048575;
 }
 /* Keep the live page tables, descriptor tables and AP stacks mapped
    while restoring all other writable kernel sections on a warm start. */
 .platform : ALIGN(4096) { */hal.o(.data .data.*) }
 .data : ALIGN(16) { data_start = .; *(.data .data.* .got .got.* .init_array* .PyRuntime) data_end = .; }
 .platform_bss (NOLOAD) : ALIGN(4096) {
   */hal.o(.bss .bss.* COMMON)
   data_backup = .;
   . += SIZEOF(.data);
 }
 .bss (NOLOAD) : ALIGN(4096) {
   bss_start = .; *(.bss .bss.* COMMON) bss_end = .;
 }
 /* An empty .tdata section does not advance the location counter.
    Align it explicitly so .tbss cannot precede the TLS image. */
 . = ALIGN(64);
 tls_start = .;
 .tdata : { *(.tdata .tdata.*) }
 tls_data_end = .;
 .tbss (NOLOAD) : { *(.tbss .tbss.*) tls_end = .; }
 ASSERT(tls_end >= tls_data_end && tls_data_end >= tls_start, "invalid TLS bounds")
 /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
