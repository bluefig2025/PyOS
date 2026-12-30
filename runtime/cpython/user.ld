ENTRY(user_start)
SECTIONS {
 . = 0x400000000000;
 .text : { KEEP(*(.text.user_start)) *(.text .text.*) }
 . = 0x400000400000;
 .rodata : { *(.rodata .rodata.*) }
 . = 0x400001200000;
 .data : { *(.data .data.* .got .got.* .init_array* .PyRuntime) }
 .bss : { *(.bss .bss.* COMMON) }
 /* An empty .tdata section does not advance the location counter.
    Align it explicitly so .tbss cannot precede the TLS image. */
 . = ALIGN(64);
 tls_start = .;
 .tdata : { *(.tdata .tdata.*) }
 tls_data_end = .;
 .tbss (NOLOAD) : { *(.tbss .tbss.*) tls_end = .; }
 ASSERT(tls_end >= tls_data_end && tls_data_end >= tls_start, "invalid TLS bounds")
 heap_start = ALIGN(4096);
 ASSERT(heap_start < 0x400001500000, "CPython process data too large")
 /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) }
}
