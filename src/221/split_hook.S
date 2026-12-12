/* SPDX-License-Identifier: GPL-3.0-or-later */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global split_entry
.type split_entry,%function
.thumb_func
split_entry:
 /* Replay E036FA98..FA9F. r1:r2 = actual limit, r0 = headroom,
  * r7 = current file bytes (lo). The following SUBS overwrites NZCV. */
 ldr r1,[r0,r5]
 ldr.w r0,[r4,#0x244]
 ldr r7,[r7,r5]
 push {r0-r3,r12,lr}
 mov r0,r5
 mov r3,r7
 bl split_requested
 cbz r0,1f
 /* Make only this comparison see (256 MiB + headroom), so the
  * original strict comparison fires when written bytes exceed 256 MiB. */
 ldr r2,[sp]
 add.w r2,r2,#0x10000000
 movs r1,#0
 strd r1,r2,[sp,#4]
1:
 pop {r0-r3,r12,lr}
 ldr pc,=0xe036faa1
.size split_entry,.-split_entry
.ltorg
.section .note.GNU-stack,"",%progbits
