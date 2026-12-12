/* SPDX-License-Identifier: GPL-2.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global level_layout_entry
.type level_layout_entry,%function
.thumb_func
level_layout_entry:
 /* E0A69EE8: BL / CMP #1 / BEQ. The parent saves LR. Keep both the
  * preceding output check and the following E07C6D7E exclusion intact. */
 ldr r12,=0xe0770071
 blx r12
 cmp r0,#1
 bne 1f
 push {r0-r3,r12,lr}
 bl level_layout_decide
 str r0,[sp]
 pop {r0-r3,r12,lr}
1:
 ldr lr,=0xe0a69eed
 cmp r0,#1
 beq 2f
 ldr pc,=0xe0a69ef1
2:
 ldr pc,=0xe0a69f29
.size level_layout_entry,.-level_layout_entry
.ltorg
.section .note.GNU-stack,"",%progbits
