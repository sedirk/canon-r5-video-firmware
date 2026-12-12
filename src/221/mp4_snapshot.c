/* SPDX-License-Identifier: GPL-2.0-or-later */
#include "mp4_snapshot.h"
#include "movie_mode.h"

enum {
#ifdef R5_UHD_LONG
    HEADER = UHD_HEADER_BYTES,
#else
    HEADER = 4u << 20,
#endif
    AUX = 1u << 20, BLOCK = 32u << 20,
    INDEX = 7114168u, SCRATCH = 249600u, CLUSTER = 512u << 10
};

static bool object(uintptr_t p, uint32_t bytes)
{
    return p && !(p & 3u) && p <= UINT32_MAX - bytes;
}

/* Pool 13 and 14 resolve to the same monotone resource on this build.
 * Require the writer's requests in construction order, with room for other
 * allocations between regions. The claimed ranges must already be granted.
 * Only the descriptor and its cursor are read, never the buffer contents. */
typedef struct {
    uintptr_t next, end;
} granted_pool;

static bool claim(granted_pool *pool, uintptr_t p, uint32_t bytes)
{
    if (p < pool->next || (p & 3u) || p > pool->end || bytes > pool->end - p)
        return false;
    pool->next = p + bytes;
    return true;
}

static bool media_grants(uintptr_t priv, granted_pool *pool, r5_uhd_observation *out)
{
    const uintptr_t resources = video_word(0x17b30, 0);
    if (!object(resources, 0x128)) return false;
    const uintptr_t arena = video_word(resources, 0x124);
    if (!object(arena, 16)) return false;
    const uint32_t used = video_word(arena, 4);
    const uintptr_t start = video_word(arena, 12);
    if (!object(start, used) || used > video_word(arena, 8)) return false;
    pool->next = start;
    pool->end = start + used;
    for (unsigned i = 0; i < 2; ++i) {
        if (!claim(pool, video_word(priv, 0x198 + 4*i), HEADER) ||
            !claim(pool, video_word(priv, 0x1a4 + 4*i), AUX))
            return false;
    }
    /* Extra header storage when reopening a file, outside the two banks. */
    const uintptr_t extra = video_word(priv, 0x1a0);
    if (extra && !claim(pool, extra, 4u << 20)) return false;
    const uintptr_t owner = video_word(priv, 0xf8);
    const uint32_t count = video_word(priv, 0xf4);
    /* owner+16 is remaining space in the current block, not a grant. */
    if (!object(owner, 16) || (count != 2 && count != 3) ||
        video_word(owner, 12) != count)
        return false;
    const uintptr_t table = video_word(owner, 8);
    if (!object(table, 16 * count)) return false;
#ifdef R5_UHD_LONG
    const uint32_t block = video_word(priv, 0xc0);
    if (block != BLOCK && block != 21u*CLUSTER && block != 43u*CLUSTER) return false;
#else
    const uint32_t block = BLOCK;
#endif
    for (unsigned i = 0; i < count; ++i) {
        const uintptr_t data = video_word(priv, 0xe8 + 4*i);
        const uintptr_t descriptor = table + 16*i;
        if (!claim(pool, data, block) || video_word(priv, 0xc0 + 16*i) != block ||
            video_word(descriptor, 0) != data || video_word(descriptor, 4) ||
            video_word(descriptor, 8) != block || video_word(descriptor, 12) != 4)
            return false;
    }
#ifdef R5_UHD_LONG
    if (!out) return true;
#endif
    out->header_workspace_bytes = HEADER;
    out->mux_blocks = out->registered_mux_blocks = count;
    out->bytes_per_mux_block = block;
    return true;
}

static r5_uhd_codec mp4_format(uintptr_t p)
{
    /* The compressor settings and the writer must agree. The nclc/nclx
     * primaries, transfer and matrix here describe BT.709. The bit depth
     * comes from the recorder, independently of those three labels. */
    if (!object(p, 0xa0) || video_word(p, 0) != 0x2034706du ||
        video_word(p, 4) != CLUSTER || video_word(p, 0xc) != 3 ||
#ifndef R5_UHD_LONG
        video_word(p, 0x20) != 30000 || video_word(p, 0x24) != 1001 ||
#endif
        video_word(p, 0x3c) != 0x736f7774u || video_word(p, 0x44) != 48000 ||
        video_word(p, 0x48) != 0x00020010u || video_word(p, 0x70) != 0x00010001u ||
        (video_word(p, 0x74) & 0xffffu) != 1 || video_word(p, 0x9c))
        return R5_UHD_OTHER;
    const uint32_t w = video_word(p, 0x18), h = video_word(p, 0x1c), codec = video_word(p, 0x34);
#ifdef R5_UHD_LONG
    if (codec != (h == 4320 ? 0x31637668u : 0x31637661u)) return R5_UHD_OTHER;
    return r5_cf_mp4(w, h, r5_cf_rate(video_word(p,0x20),video_word(p,0x24)));
#else
    if (w == 3840 && h == 2160 && codec == 0x31637661u) return R5_UHD_AVC;
    if (w == 7680 && h == 4320 && codec == 0x31637668u) return R5_UHD_HEVC;
    return R5_UHD_OTHER;
#endif
}

#ifdef R5_UHD_LONG
static const uint32_t widths[] = {
    8*UHD_INDEX_ROWS,4*UHD_INDEX_ROWS,432000,
    8*UHD_SOUND_CHUNKS,8*UHD_SOUND_CHUNKS,8*UHD_SOUND_CHUNKS,8*UHD_SOUND_CHUNKS,
    345600,32768,864000,8*UHD_INDEX_ROWS,UHD_INDEX_ROWS,3800
};
static const uint32_t limits[] = {
    UHD_INDEX_ROWS,UHD_INDEX_ROWS,108000,UHD_SOUND_CHUNKS,86400,
    4095,108000,UHD_INDEX_ROWS,UHD_INDEX_ROWS,108000
};
_Static_assert((UHD_INDEX_ROWS-108000)*13+(UHD_INDEX_ROWS-72000)*8 ==
               (108000-UHD_SOUND_CHUNKS)*32,"unchanged index arena");
static const uint8_t fields[] = {
    0x2c, 0x30, 0x34, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28, 0x10, 0x38, 0x3c, 0x0c
};
#endif

static bool read_bank(uintptr_t file, uintptr_t sample, uintptr_t work,
                      granted_pool *pool, r5_uhd_index_bank *b)
{
    /* Stock SampleInfo advertises 108,000 everywhere. The actual CTTS and
     * PCM mapping bounds follow from adjacent array addresses instead. */
    static const uint32_t bytes[] = {
        864000, 432000, 432000, 864000, 864000, 864000, 864000,
        345600, 32768, 864000, 576000, 108000, 3800
    };
#ifndef R5_UHD_LONG
    static const uint8_t fields[] = {
        0x2c, 0x30, 0x34, 0x14, 0x18, 0x1c, 0x20, 0x24, 0x28, 0x10, 0x38, 0x3c, 0x0c
    };
#endif
    if (!object(file, 0xb8) || !object(sample, 0x98)) return false;
    uintptr_t at = video_word(sample, 0x3c);
    if ((at & 7u) || !claim(pool, at, INDEX + SCRATCH)) return false;
#ifdef R5_UHD_LONG
    const uint32_t *layout = b ? widths : bytes;
    for (unsigned i=0; i<10; ++i)
        if (video_word(sample,0x14+4*i)!=(b ? limits[i] : 108000u)) return false;
#else
    for (unsigned i = 0; i < 10; ++i)
        if (video_word(sample, 0x14 + 4*i) != 108000) return false;
#endif
    for (unsigned i = 0; i < R5_SINGLE_POOL13_REQUESTS; ++i) {
        if (video_word(sample, 0x3c + 4*i) != at || video_word(file, fields[i]) != at)
            return false;
#ifdef R5_UHD_LONG
        at += layout[i];
#else
        at += bytes[i];
#endif
    }
    if (work != at || video_word(file, 0x40) || video_word(file, 0x4c) ||
        video_word(file, 0x50) || video_word(file, 0x54))
        return false;

    /* Each completed native append maintains these two independent views.
     * A split or an in-flight update cannot silently change their origin. */
    static const uint8_t counters[] = {
        0x64, 0x60, 0x68, 0x48, 0x58, 0x5c, 0x40, 0x44, 0x6c, 0x70
    };
    for (unsigned i = 0; i < 10; ++i)
        if (video_word(sample, 0x70 + 4*i) != video_word(file, counters[i])) return false;
#ifdef R5_UHD_LONG
    if (!b) {
        if (video_word(sample,0x10)) return false;
        for (unsigned off=0x40; off<=0x70; off+=4)
            if (video_word(file,off)) return false;
        return true;
    }
    b->grant.common_entries = UHD_INDEX_ROWS;
    b->grant.ctts_rows = UHD_INDEX_ROWS;
#else
    b->grant.common_entries = 108000;
    b->grant.ctts_rows = bytes[10] / 8;
#endif
    b->grant.pcm_stsc_bytes = bytes[8];
    b->frames = video_word(file, 0x60);
    b->video_chunks = video_word(file, 0x64);
    b->sync_samples = video_word(file, 0x68);
    b->dependencies = video_word(file, 0x70);
    b->pcm_chunks = video_word(file, 0x48);
    b->timecode_chunks = video_word(file, 0x44);
    b->pcm_stsc_rows = video_word(file, 0x5c);
    const uint32_t last = video_word(file, 0x6c);
    if (last >= b->grant.ctts_rows || (!b->frames && last)) return false;
    b->ctts_rows = b->frames ? last + 1 : 0;
#ifdef R5_UHD_LONG
    if (b->sync_samples>108000 || b->pcm_chunks>UHD_SOUND_CHUNKS) return false;
#endif
    return b->frames <= b->grant.common_entries && b->video_chunks <= b->frames &&
           b->sync_samples <= b->frames && b->dependencies <= b->frames &&
           b->ctts_rows <= b->frames && b->pcm_chunks <= 108000 &&
           b->timecode_chunks <= 108000 && b->pcm_stsc_rows <= 4095;
}

static uint64_t position(uintptr_t p)
{
    const uint32_t low = video_word(p, 0);
    return ((uint64_t)video_word(p, 4) << 32) | low;
}

static r5_uhd_codec storage_format(uintptr_t priv)
{
    if (!object(priv, 0x6d8) || (video_word(priv, 0x10) & 255u) != 'A' ||
        video_word(priv, 0x94) != 1 || video_word(priv, 0x8c) != CLUSTER ||
        video_word(priv, 0x6c0) || video_word(priv, 0x6c4) ||
        video_word(priv, 0x6c8) || video_word(priv, 0x6d4))
        return R5_UHD_OTHER;
    const uintptr_t first = video_word(priv, 0x134), second = video_word(priv, 0x138);
    const r5_uhd_codec codec = mp4_format(first);
#ifdef R5_UHD_LONG
    if (!codec || !object(second,0xa0) || video_word(first,0x20)!=video_word(second,0x20) ||
        video_word(first,0x24)!=video_word(second,0x24) || !r5_cf_block(codec,video_word(priv,0xc0)) ||
        !object(priv,0xcf0) || video_word(priv,0xc54) || uhd_header_limit(priv)!=HEADER)
        return R5_UHD_OTHER;
#endif
    return codec && first != second && mp4_format(second) == codec ? codec : R5_UHD_OTHER;
}

bool r5_mp4_same_file(uintptr_t priv, const r5_uhd_observation *prior)
{
    return storage_format(priv) == prior->codec && !video_word(priv, 0x154) &&
#ifdef R5_UHD_LONG
           video_word(video_word(priv,0x134),0x20)==prior->rate_num &&
           video_word(video_word(priv,0x134),0x24)==prior->rate_den &&
#endif
           video_word(priv, 0x13c) == prior->file_id >> 32 &&
           video_word(priv, 0x144) == (uint32_t)prior->file_id;
}

#ifdef R5_UHD_LONG
#include <stdatomic.h>
static _Atomic uintptr_t assigned[2][3];
static _Atomic uint32_t assigned_rate[2], assigned_step[2], assigned_codec[2];

static void set_field(uintptr_t p, unsigned off, uint32_t value)
{
    *(volatile uint32_t *)(p+off)=value;
}

/* All-or-nothing rebinding after both native allocations have returned.
 * No work area, media block, timecode or sync array moves outside its slot. */
bool uhd_prepare_mp4(uintptr_t priv)
{
    const r5_uhd_codec codec=storage_format(priv);
    if (!codec || video_word(priv,0x154)) return false;
    granted_pool pool;
    if (!media_grants(priv,&pool,0)) return false;
    uintptr_t param[2], file[2], sample[2];
    for (unsigned i=0;i<2;++i) {
        param[i]=video_word(priv,0x134+4*i);
        file[i]=video_word(priv,0x13c+4*i);
        sample[i]=video_word(priv,0x144+4*i);
        if (!read_bank(file[i],sample[i],video_word(priv,0x178+16*i),&pool,0)) return false;
    }
    for (unsigned i=0;i<2;++i) {
        uintptr_t at=video_word(sample[i],0x3c);
        atomic_store(&assigned[i][2],0);
        for (unsigned j=0;j<13;++j) {
            set_field(sample[i],0x3c+4*j,at);
            set_field(file[i],fields[j],at);
            at+=widths[j];
        }
        set_field(video_word(file[i],0x38),0,0);
        set_field(video_word(file[i],0x28),0,0);
        for (unsigned j=0;j<10;++j) set_field(sample[i],0x14+4*j,limits[j]);
        atomic_store(&assigned_rate[i],video_word(param[i],0x20));
        atomic_store(&assigned_step[i],video_word(param[i],0x24));
        atomic_store(&assigned_codec[i],codec);
        atomic_store(&assigned[i][0],param[i]);
        atomic_store(&assigned[i][1],file[i]);
        atomic_store(&assigned[i][2],sample[i]);
    }
    return true;
}

int uhd_accept_sample(uintptr_t param, uintptr_t file, uintptr_t sample)
{
    unsigned i=atomic_load(&assigned[0][2])==sample ? 0 : 1;
    if (atomic_load(&assigned[i][2])!=sample || atomic_load(&assigned[i][0])!=param ||
        atomic_load(&assigned[i][1])!=file || !object(file,0xb8) ||
        mp4_format(param)!=atomic_load(&assigned_codec[i]) ||
        video_word(param,0x20)!=atomic_load(&assigned_rate[i]) ||
        video_word(param,0x24)!=atomic_load(&assigned_step[i])) return 0;
    /* Worst case with all counts within bounds is under 8 MiB including
     * metadata and rounding. Never append beyond a physical array. */
    return video_word(file,0x60)<UHD_INDEX_ROWS && video_word(file,0x64)<UHD_INDEX_ROWS &&
           video_word(file,0x6c)<UHD_INDEX_ROWS-1 && video_word(file,0x70)<UHD_INDEX_ROWS &&
           video_word(file,0x68)<108000 && video_word(file,0x44)<108000 &&
           video_word(file,0x48)<UHD_SOUND_CHUNKS && video_word(file,0x5c)<4095 &&
           !video_word(file,0x40) && !video_word(file,0x4c) &&
           !video_word(file,0x50) && !video_word(file,0x54);
}
#endif

bool r5_mp4_snapshot(uintptr_t priv, r5_uhd_observation *out)
{
    const r5_uhd_codec codec = storage_format(priv);
    if (!out || !codec) return false;
    const uint32_t slot = video_word(priv, 0x154);
    if (slot > 1) return false;
    const uintptr_t file = video_word(priv, 0x13c + 4*slot);
    const uintptr_t sample = video_word(priv, 0x144 + 4*slot);
    if (!object(file, 0xb8) || !object(sample, 0x98)) return false;
    const uint64_t start = position(priv + 0x1b8), cursor = position(sample + 8);
    granted_pool pool;
    if (cursor <= start || !media_grants(priv, &pool, out)) return false;
    for (unsigned i = 0; i < 2; ++i) {
        if (!read_bank(i == slot ? file : video_word(priv, 0x13c + 4*i),
                       i == slot ? sample : video_word(priv, 0x144 + 4*i),
                       video_word(priv, 0x178 + 16*i), &pool, &out->banks[i]))
            return false;
    }
    out->active_bank = slot;
    out->pcm_samples_per_channel = video_word(file, 0x58);
    out->media_bytes = cursor - start;
    out->file_id = ((uint64_t)file << 32) | sample;
#ifdef R5_UHD_LONG
    const uintptr_t param = video_word(priv,0x134+4*slot);
    out->width = video_word(param,0x18);
    out->height = video_word(param,0x1c);
    out->rate_num = video_word(param,0x20);
    out->rate_den = video_word(param,0x24);
    out->codec = codec;
#else
    out->width = codec == R5_UHD_AVC ? 3840 : 7680;
    out->height = codec == R5_UHD_AVC ? 2160 : 4320;
    out->codec = codec;
    out->rate_num = 30000;
    out->rate_den = 1001;
#endif
    out->cluster_bytes = CLUSTER;
    out->standard_ipb_sdr_8bit = out->stereo_pcm16_48000 = true;
    out->both_banks_verified = true;
    return video_word(priv, 0x154) == slot && video_word(priv, 0x13c + 4*slot) == file &&
           video_word(priv, 0x144 + 4*slot) == sample && position(sample + 8) == cursor;
}
