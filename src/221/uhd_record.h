/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_UHD_RECORD_H
#define R5_UHD_RECORD_H
#include <stdint.h>

void uhd_write_complete(uint32_t take, uintptr_t ctx, uint32_t high, uint32_t low);
/* Zero leaves the legacy FHD and original duration logic in charge. */
uint32_t uhd_duration(uint32_t take, uint32_t elapsed);
#endif
