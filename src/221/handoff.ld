/* SPDX-License-Identifier: GPL-2.0-or-later
 * Based on r-mod's XPan linker layout. Keep LMA contiguous across aligned VMAs. */
ENTRY(_start)
SECTIONS {
 . = @AUTOEXEC_BASE@;
 .entry : { KEEP(*(.entry)) . = ALIGN(32); . += 16; }
 _resident_load = ALIGN(LOADADDR(.entry) + SIZEOF(.entry), 16);
 .resident @RESIDENT_BASE@ : AT(_resident_load) {
    _resident_start = .;
    *(.resident) *(.resident_text) *(.text .text.*)
    *(.resident_rodata) *(.rodata .rodata.*) *(.resident_data) *(.data .data.*)
 }
 .root ALIGN(16384) : AT(_resident_load + ADDR(.root) - _resident_start) {
    KEEP(*(.resident_root))
 }
 .shadow ALIGN(4096) : AT(_resident_load + ADDR(.shadow) - _resident_start) {
    KEEP(*(.resident_page))
    . = ALIGN(16);
    _resident_data_end = .;
 }
 .bss ALIGN(4096) (NOLOAD) : AT(ADDR(.bss)) {
    _bss_start = .;
    *(.bss .bss.*) . = ALIGN(32);
    _bss_objects_end = .;
    . += 1024; _secondary_stack_top = .;
    . += @STACK_BYTES@; _private_stack_top = .; _reserved_end = .;
 }
 _footer_load = _resident_load + _resident_data_end - _resident_start;
 .footer _footer_load : AT(_footer_load) { KEEP(*(.footer)) }
 _resident_load_offset = _resident_load - @AUTOEXEC_BASE@;
 _image_bytes = LOADADDR(.footer) + SIZEOF(.footer) - @AUTOEXEC_BASE@;
 /DISCARD/ : { *(.comment) *(.note*) *(.ARM.exidx*) *(.ARM.extab*) }
 ASSERT((_reserved_end & 15)==0, "reservation alignment")
 ASSERT(_reserved_end < @OBJECTS_START@, "object pool overlap")
 ASSERT(SIZEOF(.root)==16384 && SIZEOF(.shadow)==4096, "mapping geometry")
 ASSERT((_footer_load & 31)==0, "footer alignment")
}
