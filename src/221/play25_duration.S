/* SPDX-License-Identifier: GPL-2.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global play25_duration_entry
.type play25_duration_entry,%function
.thumb_func
play25_duration_entry:
 /* The stock integer-rate case compares total frames to (225 * fps) << 3.
  * Keep the incoming rate and frame count intact, including in diagnostics. */
#if defined(R5_LONG_65_MIN) || defined(R5_LONG_CAPACITY)
#ifdef R5_UHD_LONG
 cmp r0,#24
 beq .Linteger_long
 cmp r0,#50
 beq .Linteger_long
#endif
 cmp r0,#25
 bne .Lstock_integer_rate
.Linteger_long:
 /* Selected recording target plus two seconds for closing the last GOP. Resume at the stock
  * unsigned branch after comparing r1 against the exact frame budget. */
#ifdef R5_LONG_CAPACITY
#include "capacity_limits.h"
 ldr r3,=CAPACITY_VIDEO_ENTRIES
#elif defined(R5_LONG_90_MIN)
 ldr r3,=135050
#else
 ldr r3,=97550
#endif
 cmp r1,r3
 ldr pc,=0xe08e1bd9
.Lstock_integer_rate:
#endif
 movs r3,#225
 muls r3,r0,r3
#if !defined(R5_LONG_65_MIN) && !defined(R5_LONG_CAPACITY)
 cmp r0,#25
 it eq
 lsleq r3,r3,#1
#endif
 ldr pc,=0xe08e1bd5
.size play25_duration_entry,.-play25_duration_entry
#ifdef R5_LONG_CAPACITY
.balign 4
.global capacity_fractional_duration_entry
.type capacity_fractional_duration_entry,%function
.thumb_func
capacity_fractional_duration_entry:
#ifdef R5_UHD_LONG
#define FRACTIONAL_ENTRIES 224000
 /* This profile also owns the preceding 23.98p comparison. */
 cmp r0,#23
 bne .Lother_fraction
 ldr r0,=CAPACITY_VIDEO_ENTRIES
 cmp r1,r0
 bls .Laccepted
 ldr pc,=0xe08e1bf5
.Lother_fraction:
#else
#define FRACTIONAL_ENTRIES CAPACITY_VIDEO_ENTRIES
#endif
 cmp r0,#29
 beq .Lrate29
 cmp r0,#59
 bne .Lunknown_rate
 ldr r0,=FRACTIONAL_ENTRIES
 cmp r1,r0
 bls .Laccepted
 ldr pc,=0xe08e1c1b
.Lrate29:
 ldr r0,=FRACTIONAL_ENTRIES
 cmp r1,r0
 bls .Laccepted
 ldr pc,=0xe08e1c05
.Laccepted:
 ldr pc,=0xe08e1c23
.Lunknown_rate:
 ldr pc,=0xe08e1bc1
.size capacity_fractional_duration_entry,.-capacity_fractional_duration_entry
#endif
.ltorg
.section .note.GNU-stack,"",%progbits
