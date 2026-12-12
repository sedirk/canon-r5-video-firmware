/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "movie_mode.h"
#include "long90_layout.h"
#ifdef R5_UHD_LONG
#include "mp4_snapshot.h"
#endif
#ifdef R5_LONG_CAPACITY
#include <stdatomic.h>
/* A supported rate alone cannot identify a mid-file format change. Bind
 * the rate to the actual sample descriptor granted at construction. */
static _Atomic uintptr_t capacity_bank[2];
static _Atomic uint32_t capacity_rate[2];
#ifdef R5_WRITER_RATE
static _Atomic uintptr_t capacity_file[2], capacity_param[2];
#ifdef R5_PAL_CAPACITY
static _Atomic uint32_t pal_cluster_bytes;
#endif
#endif
#endif

/* Index subregions of one native, monotonic MP4 writer arena. The original
 * allocator stores its cursor in the pool descriptor, outside these ranges.
 * All 28 stock requests have already returned when long90_initialize runs. */
static const uint32_t original_bytes[13] = {
    864000,432000,432000,864000,864000,864000,864000,
    345600,32768,864000,576000,108000,3800
};
static const uint32_t long_bytes[13] = {
    8*LONG90_VIDEO_ENTRIES,4*LONG90_VIDEO_ENTRIES,432000,
    8*LONG90_PCM_CHUNKS,8*LONG90_PCM_CHUNKS,8*LONG90_PCM_CHUNKS,8*LONG90_PCM_CHUNKS,
    345600,32768,864000,8*LONG90_CTTS_ROWS,LONG90_VIDEO_ENTRIES,3800
};
static const uint32_t long_counts[10] = {
    LONG90_VIDEO_ENTRIES,LONG90_VIDEO_ENTRIES,108000,LONG90_PCM_CHUNKS,86400,
    4095,108000,LONG90_CTTS_ROWS,LONG90_VIDEO_ENTRIES,108000
};
static const uint8_t file_fields[13] = {
    0x2c,0x30,0x34,0x14,0x18,0x1c,0x20,0x24,0x28,0x10,0x38,0x3c,0x0c
};
enum { INDEX_BYTES = 7114168, WORK_BYTES = 249600 };
_Static_assert((LONG90_VIDEO_ENTRIES-108000)*13 + (LONG90_CTTS_ROWS-72000)*8 ==
               (108000-LONG90_PCM_CHUNKS)*32, "constant arena footprint");

static int valid(uintptr_t p, uint32_t length)
{
    return p && !(p & 3u) && p <= UINT32_MAX-length;
}

static void put(uintptr_t p, uint32_t offset, uint32_t value)
{
    *(volatile uint32_t *)(p+offset) = value;
}

#ifdef R5_LONG_CAPACITY
int capacity_cluster_ok(uintptr_t param)
{
    if (!valid(param,0xa0)) return 0;
    const uint32_t bytes=video_word(param,4);
    return bytes>=512u && bytes<=262144u && !(bytes & (bytes-1u));
}

uint32_t capacity_format_rate(uintptr_t p)
{
    if (!valid(p,0xa0) || video_word(p,0)!=0x2034706du || video_word(p,0x34)!=0x31637661u ||
        video_word(p,0x3c)!=0x736f7774u || *(volatile uint16_t *)(p+0x18)!=1920 ||
        *(volatile uint16_t *)(p+0x1c)!=1080 || video_word(p,0x44)!=48000 ||
        video_word(p,0x48)!=0x00020010u || video_word(p,0x9c)) return 0;
#ifdef R5_UHD_LONG
    /* CFexpress FHD uses the paired 8 MiB writer. Never also arm the SD
     * timer or its missing-sample fallback for a 512 KiB cluster. */
    if (video_word(p,4) == (512u << 10)) return 0;
#endif
    const uint32_t num=video_word(p,0x20), den=video_word(p,0x24);
    if (den && den<=UINT32_MAX/25u && num==25u*den) return 2500;
    if (den==1001 && num==30000) return 2997;
    if (den==1001 && num==60000) return 5994;
    return 0;
}
#else
int long90_format(uintptr_t p)
{
    if (!valid(p,0xa0)) return 0;
    uint32_t den = video_word(p,0x24);
    return video_word(p,0)==0x2034706du && video_word(p,0x34)==0x31637661u &&
           video_word(p,0x3c)==0x736f7774u &&
           *(volatile uint16_t *)(p+0x18)==1920 && *(volatile uint16_t *)(p+0x1c)==1080 &&
           den && den<=UINT32_MAX/25u && video_word(p,0x20)==25u*den &&
           video_word(p,0x44)==48000 && video_word(p,0x48)==0x00020010u && !video_word(p,0x9c);
}
#endif

static int fresh(uintptr_t file, uintptr_t sample)
{
    /* SampleInfo+8/+0xc is the 64-bit media byte position. A fresh file
     * can start its payload at a nonzero offset. Native FileInfo binding
     * uses the counters at +0x70..0x94 for its array offsets. */
    if (video_word(sample,0x10)) return 0;
    for (unsigned f=0x70; f<=0x94; f+=4)
        if (video_word(sample,f)) return 0;
    for (unsigned f=0x40; f<=0x70; f+=4)
        if (video_word(file,f)) return 0;
    return 1;
}

static uintptr_t check_bank(uintptr_t file, uintptr_t sample, int extended)
{
    if (!valid(file,0xb8) || !valid(sample,0x98)) return 0;
    uintptr_t base=video_word(sample,0x3c);
    if (!valid(base,INDEX_BYTES) || (base & 7u)) return 0;
    for (unsigned i=0; i<10; ++i)
        if (video_word(sample,0x14+4*i)!=(extended ? long_counts[i] : 108000u)) return 0;
    uintptr_t addr=base;
    for (unsigned i=0; i<13; ++i) {
        if (video_word(sample,0x3c+4*i)!=addr || video_word(file,file_fields[i])!=addr)
            return 0;
        addr += extended ? long_bytes[i] : original_bytes[i];
    }
    return addr==base+INDEX_BYTES ? base : 0;
}

/* The disk header workspace and both banks retain exactly their original
 * boundaries. Refuse interleaved arena allocations or an incomplete bank. */
static int both_banks(uintptr_t priv, int extended)
{
    if (!valid(priv,0xc78)) return 0;
    uintptr_t base[2];
    for (unsigned bank=0; bank<2; ++bank) {
        uintptr_t file=video_word(priv,0x13c+4*bank), sample=video_word(priv,0x144+4*bank);
        base[bank]=check_bank(file,sample,extended);
        if (!base[bank] || !valid(base[bank],INDEX_BYTES+WORK_BYTES) ||
            video_word(priv,0x178+16*bank)!=base[bank]+INDEX_BYTES ||
            (!extended && !fresh(file,sample))) return 0;
    }
    return base[0]+INDEX_BYTES+WORK_BYTES<=base[1] || base[1]+INDEX_BYTES+WORK_BYTES<=base[0];
}

static void bind_fresh(uintptr_t file, uintptr_t sample, int extended)
{
    uintptr_t addr=video_word(sample,0x3c);
    for (unsigned i=0; i<13; ++i) {
        put(sample,0x3c+4*i,addr);
        put(file,file_fields[i],addr);
        addr += extended ? long_bytes[i] : original_bytes[i];
    }
    /* These are the two sentinels cleared by the native FileInfo initializer. */
    put(video_word(file,0x38),0,0);
    put(video_word(file,0x28),0,0);
    for (unsigned i=0; i<10; ++i)
        put(sample,0x14+4*i,extended ? long_counts[i] : 108000u);
}

#ifdef R5_LONG_CAPACITY
uint32_t capacity_gui_rate(void)
{
    const uintptr_t gui=video_word(0x171dc,0);
    if (!valid(gui,0x1e00) || !video_mode_supported()) return 0;
    const uint32_t rate=video_word(gui,0xf18);
    return (rate==2500 || rate==2997 || rate==5994) && video_word(0x171dc,0)==gui ? rate : 0;
}
#else
static int ordinary_25p(void)
{
    uintptr_t gui=video_word(0x171dc,0);
    return valid(gui,0x1e00) && video_mode_supported() && video_word(gui,0xf18)==2500 &&
           video_word(0x171dc,0)==gui;
}
#endif

void long90_initialize(uintptr_t priv)
{
#ifdef R5_UHD_LONG
    if (uhd_prepare_mp4(priv)) return;
#endif
#ifdef R5_LONG_CAPACITY
#ifdef R5_WRITER_RATE
    if (!valid(priv,0xc78) || video_word(priv,0x94)!=1 || video_word(priv,0x154)) return;
    const uint32_t rate = capacity_format_rate(video_word(priv,0x134));
    if (!capacity_gui_allows(capacity_gui_rate(),rate) ||
#else
    const uint32_t rate=capacity_gui_rate();
    if (!rate || !valid(priv,0xc78) || video_word(priv,0x94)!=1 || video_word(priv,0x154) ||
        capacity_format_rate(video_word(priv,0x134))!=rate ||
#endif
        capacity_format_rate(video_word(priv,0x138))!=rate ||
        !capacity_cluster_ok(video_word(priv,0x134)) || !capacity_cluster_ok(video_word(priv,0x138)) ||
        !both_banks(priv,0)) return;
#ifdef R5_PAL_CAPACITY
    if (rate == 2500) {
        const uint32_t cluster = video_word(video_word(priv,0x134),4);
        if (cluster != video_word(video_word(priv,0x138),4) ||
            cluster < 512u || cluster > 262144u || (cluster & (cluster-1u))) return;
        atomic_store(&pal_cluster_bytes,cluster);
    }
#endif
#else
    if (!ordinary_25p() || !valid(priv,0xc78) || video_word(priv,0x94)!=1 || video_word(priv,0x154) ||
        !long90_format(video_word(priv,0x134)) || !long90_format(video_word(priv,0x138)) ||
        !both_banks(priv,0)) return;
#endif
    for (unsigned bank=0; bank<2; ++bank) {
#ifdef R5_LONG_CAPACITY
        atomic_store(&capacity_bank[bank], 0);
        atomic_store(&capacity_rate[bank], rate);
#ifdef R5_WRITER_RATE
        atomic_store(&capacity_file[bank], video_word(priv,0x13c+4*bank));
        atomic_store(&capacity_param[bank], video_word(priv,0x134+4*bank));
#endif
        atomic_store(&capacity_bank[bank], video_word(priv,0x144+4*bank));
#endif
        bind_fresh(video_word(priv,0x13c+4*bank),video_word(priv,0x144+4*bank),1);
    }
}

int long90_granted(uintptr_t priv)
{
    return both_banks(priv,1);
}

#ifdef R5_WRITER_RATE
int capacity_primary_5994(uintptr_t param, uintptr_t file, uintptr_t sample)
{
    return atomic_load(&capacity_bank[0])==sample && atomic_load(&capacity_rate[0])==5994 &&
           atomic_load(&capacity_file[0])==file && atomic_load(&capacity_param[0])==param;
}
#endif

#ifdef R5_PAL_CAPACITY
/* A writer report owns a live private object. Verify both of its original
 * parameter/file/sample bindings and the cluster fixed at allocation. The
 * per-sample callback separately checks the live object it actually owns. */
uint32_t capacity_pal_pair_cluster(uintptr_t priv)
{
    const uint32_t cluster = atomic_load(&pal_cluster_bytes);
    if (!cluster) return 0;
    for (unsigned i=0; i<2; ++i) {
        const uintptr_t param = video_word(priv,0x134+4*i);
        if (atomic_load(&capacity_rate[i])!=2500 || atomic_load(&capacity_param[i])!=param ||
            atomic_load(&capacity_file[i])!=video_word(priv,0x13c+4*i) ||
            atomic_load(&capacity_bank[i])!=video_word(priv,0x144+4*i) ||
            capacity_format_rate(param)!=2500 || video_word(param,4)!=cluster) return 0;
    }
    return cluster;
}
#endif

/* Each incoming sample carries the actual parameter, file and index objects.
 * Normally native writer setup recreates stock tables for a new take. A
 * reused extended bank can also revert prior to its first off-format sample.
 * Refuse to reinterpret a partially populated file using another format. */
int long90_accept_sample(uintptr_t param, uintptr_t file, uintptr_t sample)
{
#ifdef R5_WRITER_RATE
    /* Capture the take on entry; a completion delayed past STOP cannot
     * qualify a new recording, even if Canon reuses all its object addresses. */
    const uint32_t take = capacity_sample_take();
    if (!valid(sample,0x98)) return 1;
#ifdef R5_UHD_LONG
    if (video_word(sample,0x14)==UHD_INDEX_ROWS)
        return uhd_accept_sample(param,file,sample);
#endif
    if (video_word(sample,0x14)!=LONG90_VIDEO_ENTRIES) {
        if (take && valid(file,0xb8) && capacity_writer_clock(capacity_format_rate(param)) && capacity_gui_rate())
            capacity_note_5994_sample(take,0,0);
        return 1;
    }
#else
#ifdef R5_WRITER_DIAGNOSTIC
    const uint32_t take = capacity_trace_sample_enter();
#endif
    if (!valid(sample,0x98) || video_word(sample,0x14)!=LONG90_VIDEO_ENTRIES) return 1;
#endif
#ifdef R5_LONG_CAPACITY
    const uint32_t rate=capacity_format_rate(param);
#ifdef R5_WRITER_RATE
#ifdef R5_PAL_CAPACITY
    /* A fresh PAL bank can be returned to stock before the first sample if
     * the GUI has switched to an unsupported mode. That native fallback
     * must not arm the PAL timer's 30-second missing-progress close. */
    const uint32_t sample_take = rate==2500 && !capacity_gui_rate() ? 0 : take;
#else
    const uint32_t sample_take = take;
#endif
    if (sample_take && capacity_writer_clock(rate)) capacity_note_5994_sample(sample_take,0,0);
#endif
    if (rate && valid(file,0xb8) && capacity_cluster_ok(param)) {
        for (unsigned i=0; i<2; ++i) {
            if (atomic_load(&capacity_bank[i])!=sample || atomic_load(&capacity_rate[i])!=rate)
                continue;
#ifdef R5_WRITER_RATE
            if (capacity_writer_clock(rate) && (atomic_load(&capacity_file[i])!=file ||
                               atomic_load(&capacity_param[i])!=param)) continue;
            if (video_word(file,0x60) || video_word(file,0x58) ||
                capacity_gui_allows(capacity_gui_rate(),rate)) {
#else
            if (video_word(file,0x60) || video_word(file,0x58) || capacity_gui_rate()==rate) {
#endif
#ifdef R5_PAL_CAPACITY
                uint32_t cluster = 0;
                if (rate==2500) {
                    cluster = atomic_load(&pal_cluster_bytes);
                    if (!cluster || cluster!=video_word(param,4)) return 0;
                }
                const int room = capacity_tables_room(file,0,64,cluster);
#else
                const int room = capacity_tables_room(file,0,64);
#endif
#ifdef R5_WRITER_RATE
                if (room && sample_take && capacity_writer_clock(rate) && i==0)
                    capacity_note_5994_sample(sample_take,file,capacity_sample_key(sample,rate));
#endif
#ifdef R5_WRITER_DIAGNOSTIC
                if (room && rate == 5994) capacity_trace_sample_accepted(take);
#endif
                return room;
            }
        }
    }
#else
    if (long90_format(param) && valid(file,0xb8)) {
        /* During finalization the GUI can already be leaving recording. Use
         * its mode only at startup, prior to the first sample in a fresh bank. */
        if (video_word(file,0x60) || video_word(file,0x58) || ordinary_25p()) return 1;
    }
#endif
    if (!check_bank(file,sample,1) || !fresh(file,sample)) return 0;
    bind_fresh(file,sample,0);
    return 1;
}
