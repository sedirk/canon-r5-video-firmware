/* SPDX-License-Identifier: GPL-3.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global hist_notify_entry
.type hist_notify_entry,%function
.thumb_func
hist_notify_entry:
 push {r0-r3,r12,lr}
 mrs r12,apsr
 sub sp,#8
 str r12,[sp]
 mov r0,r6
 bl hist_notify
 ldr r12,[sp]
 msr APSR_nzcvqg,r12
 add sp,#8
 pop {r0-r3,r12,lr}
 /* Exact replaced operation at E07D2908; leave stock copy and callback intact. */
 movs r2,#0x18
 mov r1,r6
 movw r3,#0x180c
 ldr pc,=0xe07d2911
.size hist_notify_entry,.-hist_notify_entry
.ltorg
.balign 4
.global hist_gate_entry
.type hist_gate_entry,%function
.thumb_func
hist_gate_entry:
 /* Original BL and local CMP/BEQ at E077A298. The parent saves its own LR. */
 ldr r12,=0xe0770071
 blx r12
 cmp r0,#1
 bne 1f
 push {r0-r3,r12,lr}
 mov r1,r5
 bl hist_decide
 str r0,[sp]
 pop {r0-r3,r12,lr}
1:
 ldr lr,=0xe077a29d
 cmp r0,#1
 beq 2f
 ldr pc,=0xe077a2a1
2:
 ldr pc,=0xe077a2b3
.size hist_gate_entry,.-hist_gate_entry
.ltorg
.section .note.GNU-stack,"",%progbits
