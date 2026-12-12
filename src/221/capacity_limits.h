/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_CAPACITY_LIMITS_H
#define R5_CAPACITY_LIMITS_H
/* Shared by the writer and playback comparison. Each bank still occupies
 * exactly the storage returned by its original 14 allocations. */
#define CAPACITY_VIDEO_ENTRIES 216000
#define CAPACITY_CTTS_ROWS 216000
#define CAPACITY_PCM_CHUNKS 28125
#define CAPACITY_CLOSE_ROWS 900
#define CAPACITY_CLOSE_BYTES 131072
#endif
