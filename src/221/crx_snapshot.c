/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "crx_snapshot.h"
#include "movie_mode.h"

enum {
    CLUSTER = 512u << 10,
    INDEX_BYTES = 8u << 20,
    WORK_BYTES = 16u << 20,
    MUX_BYTES = 32u << 20,
    TRACK_BYTES = 0x1f0,
    TRACKS = 4,
    VIDEO_ROWS = 108000,
    OFFSET_ROWS = VIDEO_ROWS / 15
};

static bool region(uintptr_t p, uint32_t bytes)
{
    return p && !(p & 3u) && p <= UINT32_MAX - bytes;
}

/* The CRX mux owns a copy of each descriptor. Verify its registration,
 * the writer's two pointer arrays, and five non-overlapping allocations. */
static bool buffers(uintptr_t p, uintptr_t workspace, r5_crm_trial_grant *g)
{
    const uintptr_t mux = video_word(p, 0xe4);
    /* mux+0x10 counts free bytes in the current block, not its capacity. */
    if (!region(mux, 0xb8) || video_word(p, 0xdc) != 3 || video_word(p, 0xe0) != MUX_BYTES ||
        video_word(mux, 12) != 3)
        return false;
    const uintptr_t table = video_word(mux, 8);
    const uintptr_t work = video_word(p, 0x150);
    if (!region(table, 3 * 16) || !region(work, WORK_BYTES) ||
        video_word(p, 0x148) != WORK_BYTES ||
        (workspace < work + WORK_BYTES && work < workspace + INDEX_BYTES))
        return false;
    for (unsigned i = 0; i < 3; ++i) {
        const uintptr_t block = video_word(p, 0xd0 + 4*i);
        const uintptr_t local = p + 0xa0 + 16*i, registered = table + 16*i;
        if (!region(block, MUX_BYTES) ||
            video_word(local, 0) != block || video_word(local, 4) || video_word(local, 8) != MUX_BYTES ||
            video_word(registered, 0) != block || video_word(registered, 4) ||
            video_word(registered, 8) != MUX_BYTES || video_word(registered, 12) != 4 ||
            (block < work + WORK_BYTES && work < block + MUX_BYTES) ||
            (block < workspace + INDEX_BYTES && workspace < block + MUX_BYTES))
            return false;
        for (unsigned j = 0; j < i; ++j) {
            const uintptr_t other = video_word(p, 0xd0 + 4*j);
            if (block < other + MUX_BYTES && other < block + MUX_BYTES)
                return false;
        }
    }
    g->registered_data_blocks = 3;
    g->smallest_data_block_bytes = MUX_BYTES;
    g->work_bytes = WORK_BYTES;
    return true;
}

static bool tracks(uintptr_t state, uintptr_t post_index, r5_uhd_observation *s)
{
    static const uint32_t ids[TRACKS] = {0x20000000u, 0x10000005u, 0x40000009u, 0x8000000au};
    const uint32_t frames = video_word(state, 12);
    r5_crm_trial_grant *g = &s->crm;
    if (!frames || frames > VIDEO_ROWS || video_word(state, 0x3c) != 8192 ||
        video_word(state, 0x40) != 4320)
        return false;
    g->video_frames = frames;
    g->video_size_entries = video_word(state, 0x34);
    /* Each size array belongs to one track. The start of the next array
     * and the first post-index allocation bound all four co64 tables. */
    uintptr_t end = post_index;
    for (unsigned i = TRACKS; i-- > 0;) {
        const uintptr_t row = state + TRACK_BYTES*i;
        const uintptr_t sizes = video_word(row, 4), offsets = video_word(row, 0);
        const uint32_t entries = video_word(row, 0x34);
        if (video_word(row, 0x30) != ids[i] || entries != (i ? 1u : VIDEO_ROWS) ||
            ((sizes | offsets) & 3u) || sizes < state + TRACKS*TRACK_BYTES ||
            sizes >= offsets || offsets >= end || offsets - sizes < entries*4u ||
            end - offsets != OFFSET_ROWS*8u)
            return false;
        g->samples_per_full_chunk[i] = video_word(row, 0x18);
        g->offset_entries[i] = (end - offsets) >> 3;
        g->occupied_chunks[i] = video_word(row, 8);
        end = sizes;

        /* A callback may arrive between interleaved appends. Require each
         * sample count to agree with its own co64 usage, with at most one
         * group's skew against the current video position. */
        const uint32_t samples = video_word(row, 12);
        const uint32_t group = i == 1 ? 24024u : 15u;
        const uint32_t chunks = g->occupied_chunks[i];
        if (!chunks || chunks > OFFSET_ROWS || samples <= (chunks - 1)*group ||
            samples > chunks*group)
            return false;
        if (i == 1) {
            if (video_word(row, 0x10) != 48000 || video_word(row, 0x14) != 1 ||
                video_word(row, 0x38) != 2 || video_word(row, 0x3c) != 16 ||
                video_word(sizes, 0) != 0x04000000u ||
                samples*5u + 5u*group < frames*8008u || samples*5u > frames*8008u + 5u*group)
                return false;
            s->pcm_samples_per_channel = samples;
        } else if (video_word(row, 0x10) != 30000 || video_word(row, 0x14) != 1001 ||
                   samples + group < frames || samples > frames + group)
            return false;
    }
    return r5_crm_trial_room(g);
}

static bool primary_storage(uintptr_t p)
{
    /* Slot zero is the single primary file. In particular +0x78 is the
     * cluster size. +0x7c is the larger of cluster and device alignment. */
    if (!region(p, 0x5820) || video_word(p, 0x174) || video_word(p, 8) == UINT32_MAX ||
        *(const volatile uint8_t *)(p + 0x5142) != 'A' || video_word(p, 0x80) != 1 ||
        video_word(p, 0x78) != CLUSTER || video_word(p, 0x7c) < CLUSTER ||
        video_word(p, 0x4580) != 30000 || video_word(p, 0x4584) != 1001 ||
        video_word(p, 0x45ac) != 8192 || video_word(p, 0x45b4) != 4320)
        return false;
    return true;
}

bool r5_crx_same_file(uintptr_t p, const r5_uhd_observation *prior)
{
    if (!primary_storage(p) || p + 0x1a00 != prior->file_id >> 32) return false;
    const uintptr_t w = video_word(p, 0x1a00);
    return region(w, INDEX_BYTES) && video_word(p, 0x1a04) == INDEX_BYTES &&
           video_word(w, 0x4c) == (uint32_t)prior->file_id;
}

bool r5_crx_snapshot(uintptr_t p, r5_uhd_observation *s)
{
    if (!s || !primary_storage(p)) return false;
    const uintptr_t handle = p + 0x1a00;
    const uintptr_t w = video_word(handle, 0);
    if (!region(w, INDEX_BYTES) || video_word(handle, 4) != INDEX_BYTES ||
        !buffers(p, w, &s->crm) || video_word(w, 4) != 0x43585243u ||
        video_word(w, 0x14) != CLUSTER || video_word(w, 0x1c) != TRACKS ||
        video_word(w, 0x20) != p + 0x1b70)
        return false;
    const uintptr_t state = video_word(w, 0x4c);
    const uintptr_t arena_end = video_word(w, 0xc0), post_index = video_word(w, 0xc4);
    if ((state & 3u) || state < w + 0xe0 || state > w + INDEX_BYTES - TRACKS*TRACK_BYTES ||
        post_index > arena_end || arena_end > w + INDEX_BYTES)
        return false;
    const uint32_t hi = video_word(w, 0xd4), lo = video_word(w, 0xd0);
    if (!tracks(state, post_index, s))
        return false;
    const uint64_t bytes = ((uint64_t)hi << 32) | lo;
    const uint32_t frames = s->crm.video_frames;
    /* Corroborate the controller's standard-quality flag using the measured
     * cumulative media volume. Standard is about 10.85 MB per frame, Light
     * about 7.1 MB. Do not use the workstation's nominal bitrate field. */
#ifdef R5_UHD_LONG
    const bool standard = bytes >= 9000000ull*frames && bytes <= 13000000ull*frames;
    if ((!standard && (bytes < 6000000ull*frames || bytes > 8500000ull*frames)) ||
#else
    if (bytes < 9000000ull*frames || bytes > 13000000ull*frames ||
#endif
        video_word(w, 0xd4) != hi || video_word(w, 0xd0) != lo ||
        video_word(state, 12) != frames || video_word(state + TRACK_BYTES, 12) != s->pcm_samples_per_channel ||
        video_word(w, 0x4c) != state || video_word(handle, 0) != w || video_word(p, 0x174))
        return false;
    s->file_id = ((uint64_t)handle << 32) | state;
    s->media_bytes = bytes;
    s->active_bank = 0;
    s->codec = R5_UHD_CRAW;
    s->width = 8192;
    s->height = 4320;
    s->rate_num = 30000;
    s->rate_den = 1001;
    s->cluster_bytes = CLUSTER;
    s->stereo_pcm16_48000 = true;
#ifdef R5_UHD_LONG
    s->standard_crm = standard;
#else
    s->standard_crm = true;
#endif
    return true;
}
