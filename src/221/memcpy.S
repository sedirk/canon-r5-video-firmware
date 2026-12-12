/* SPDX-License-Identifier: GPL-3.0-or-later
 * LLVM lowers the multi_shape assignment to the ARM EABI copy helper. */
.syntax unified
.cpu cortex-a9
.thumb
.section .resident_text,"ax",%progbits
.balign 4
.global __aeabi_memcpy
.type __aeabi_memcpy,%function
.thumb_func
__aeabi_memcpy:
 cbz r2,2f
1:
 ldrb r3,[r1],#1
 strb r3,[r0],#1
 subs r2,#1
 bne 1b
2:
 bx lr
.size __aeabi_memcpy,.-__aeabi_memcpy
#if defined(R5_UHD_35) || defined(R5_UHD_LONG)
/* The EABI suffix guarantees alignment of the buffers, not the length. */
.balign 4
.global __aeabi_memcpy8
.type __aeabi_memcpy8,%function
.thumb_func
__aeabi_memcpy8:
 cmp r2,#4
 blo __aeabi_memcpy
 ldr r3,[r1],#4
 str r3,[r0],#4
 subs r2,#4
 b __aeabi_memcpy8
.size __aeabi_memcpy8,.-__aeabi_memcpy8
.balign 4
.global __aeabi_memclr8
.type __aeabi_memclr8,%function
.thumb_func
__aeabi_memclr8:
 movs r2,#0
1:
 cmp r1,#4
 blo 2f
 str r2,[r0],#4
 subs r1,#4
 b 1b
2:
 cbz r1,3f
 strb r2,[r0],#1
 subs r1,#1
 b 2b
3:
 bx lr
.size __aeabi_memclr8,.-__aeabi_memclr8
#endif
.section .note.GNU-stack,"",%progbits
