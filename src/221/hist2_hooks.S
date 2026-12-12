/* SPDX-License-Identifier: GPL-3.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits

/* Both replaced windows are BL / CMP / Bcc. Restore the stock BL's LR and
 * reissue the CMP. Each parent already saved its own return address. */
.balign 4
.global hist_layout_entry
.type hist_layout_entry,%function
.thumb_func
hist_layout_entry:
 ldr r12,=0xe0770071
 blx r12
 cmp r0,#1
 bne 1f
 push {r0-r3,r12,lr}
 bl hist_layout_decide
 str r0,[sp]
 pop {r0-r3,r12,lr}
1:
 ldr lr,=0xe0a6a379
 cmp r0,#1
 beq 2f
 ldr pc,=0xe0a6a37d
2:
 ldr pc,=0xe0a6a393
.size hist_layout_entry,.-hist_layout_entry
.ltorg

.balign 4
.global hist_counter_entry
.type hist_counter_entry,%function
.thumb_func
hist_counter_entry:
 /* E0B0C2C0 is a leaf using only r0. Save all other volatile registers. */
 push {r0-r3,r12,lr}
 ldr r12,=0xe0b0c2c1
 blx r12
 bl hist_counter_decide
 str r0,[sp]
 pop {r0-r3,r12,lr}
 ldr lr,=0xe05ff7a1
 cmp r0,#0
 bne 1f
 ldr pc,=0xe05ff7a5
1:
 ldr pc,=0xe05ff749
.size hist_counter_entry,.-hist_counter_entry
.ltorg
.section .note.GNU-stack,"",%progbits
