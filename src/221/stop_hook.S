/* SPDX-License-Identifier: GPL-2.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global stop_entry
.type stop_entry,%function
.thumb_func
stop_entry:
 /* E0B0BD6C: preserve the skip condition and call the stock getter. */
 cbnz r0,1f
 ldr lr,=0xe07700c7
 blx lr
 push {r1-r3,r12}
 mov r1,r4
 bl probe_duration
 pop {r1-r3,r12}
 ldr lr,=0xe0b0bd73
 cmp r0,r4
 ldr pc,=0xe0b0bd75
1:
 ldr pc,=0xe0b0bd7f
.size stop_entry,.-stop_entry
.ltorg
.section .note.GNU-stack,"",%progbits
