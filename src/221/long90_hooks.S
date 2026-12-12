/* SPDX-License-Identifier: GPL-2.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global long90_init_entry
.type long90_init_entry,%function
.thumb_func
long90_init_entry:
 mov r0,r8
 ldr r12,=0xe03d4f81
 blx r12
 adds r5,r5,#1
 cmp r5,#2
 bne 1f
 push {r0-r3,r12,lr}
 mov r0,r7
 bl long90_initialize
 pop {r0-r3,r12,lr}
1:
 ldr lr,=0xe06124cf
 ldr pc,=0xe06124d1
.size long90_init_entry,.-long90_init_entry
.balign 4
.global long90_sample_entry
.type long90_sample_entry,%function
.thumb_func
long90_sample_entry:
 push {r0-r3,r12,lr}
 bl long90_accept_sample
 cmp r0,#0
 pop {r0-r3,r12,lr}
 beq 2f
 push.w {r2-r9,r10,lr}
 mov r9,r3
 movs r7,r0
 ldr pc,=0xe03d5515
2:
 movs r0,#1
 bx lr
.size long90_sample_entry,.-long90_sample_entry
.ltorg
.section .note.GNU-stack,"",%progbits
