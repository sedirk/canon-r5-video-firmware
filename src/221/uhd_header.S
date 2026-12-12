/* SPDX-License-Identifier: GPL-3.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global uhd_header_request
.type uhd_header_request,%function
.thumb_func
uhd_header_request:
 /* The original 4 MiB value in fp still sizes the separate read-back
  * buffer. Only the two composer requests pass through this loop. */
 push {r0-r3,r12,lr}
 mov r0,r4
 mov r1,r6
 bl uhd_header_bytes
 str r0,[sp,#4]
 pop {r0-r3,r12,lr}
 ldr r3,=0xe0611c98
 movs r2,#8
 movs r0,#14
 ldr pc,=0xe0611e43
.size uhd_header_request,.-uhd_header_request

/* Both finalize sites keep the owning MP4 private object in r4.
 * Match both allocations, independent of the GUI or current REC state. */
.macro header_compare
 push {r0-r3,r12,lr}
 mov r0,r4
 bl uhd_header_limit
 ldr r1,[sp]
 cmp r1,r0
 pop {r0-r3,r12,lr}
.endm
.balign 4
.global uhd_header_fill
.type uhd_header_fill,%function
.thumb_func
uhd_header_fill:
 ldr r0,[sp,#0x218]
 header_compare
 bhs 1f
 ldr pc,=0xe03a4359
1:
 ldr pc,=0xe03a4361
.size uhd_header_fill,.-uhd_header_fill
.balign 4
.global uhd_header_write
.type uhd_header_write,%function
.thumb_func
uhd_header_write:
 str r0,[sp,#0x20]
 ldr r0,[r5,#0x24]
 header_compare
 ldr pc,=0xe060f651
.size uhd_header_write,.-uhd_header_write
.ltorg
.section .note.GNU-stack,"",%progbits
