/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_LONG90_LAYOUT_H
#define R5_LONG90_LAYOUT_H
#include <stdint.h>

#ifdef R5_LONG_CAPACITY
#include "capacity_limits.h"
#define LONG90_VIDEO_ENTRIES CAPACITY_VIDEO_ENTRIES
#define LONG90_PCM_CHUNKS CAPACITY_PCM_CHUNKS
#define LONG90_CTTS_ROWS CAPACITY_CTTS_ROWS
uint32_t capacity_gui_rate(void);
uint32_t capacity_format_rate(uintptr_t param);
int capacity_cluster_ok(uintptr_t param);
#ifdef R5_PAL_CAPACITY
int capacity_tables_room(uintptr_t file, uint32_t rows, uint32_t bytes, uint32_t pal_cluster);
uint32_t capacity_pal_pair_cluster(uintptr_t priv);
#else
int capacity_tables_room(uintptr_t file, uint32_t rows, uint32_t bytes);
#endif
#ifdef R5_WRITER_RATE
/* Only fully corroborated physical formats can override a supported GUI. */
#ifdef R5_PAL_CAPACITY
static inline int capacity_writer_clock(uint32_t rate)
{
    return rate == 2500 || rate == 5994;
}

/* Sample objects are word aligned. Tag the witness with its granted format
 * so reuse of the same addresses at another rate cannot qualify the take. */
static inline uintptr_t capacity_sample_key(uintptr_t sample, uint32_t rate)
{
    return rate == 2500 ? (sample | 2u) : sample;
}
#else
#define capacity_writer_clock(rate) ((rate) == 5994)
#define capacity_sample_key(sample, rate) (sample)
#endif

static inline int capacity_gui_allows(uint32_t gui_rate, uint32_t writer_rate)
{
    return gui_rate && (gui_rate == writer_rate || capacity_writer_clock(writer_rate));
}
uint32_t capacity_sample_take(void);
void capacity_note_5994_sample(uint32_t take, uintptr_t file, uintptr_t sample);
int capacity_primary_5994(uintptr_t param, uintptr_t file, uintptr_t sample);
#endif
#ifdef R5_WRITER_DIAGNOSTIC
uint32_t capacity_trace_sample_enter(void);
void capacity_trace_sample_accepted(uint32_t take);
#endif
#else
#define LONG90_VIDEO_ENTRIES 136800u
#define LONG90_PCM_CHUNKS 90300u
#define LONG90_CTTS_ROWS 96000u
int long90_format(uintptr_t param);
#endif
int long90_granted(uintptr_t priv);
#endif
