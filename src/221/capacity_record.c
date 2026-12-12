/* SPDX-License-Identifier: GPL-2.0-or-later
 * Single native MP4, ordinary Full HD AVC and stereo PCM. Storage, encoder,
 * temperature, power, manual stop and all native errors retain their handlers.
 */
#include <stdatomic.h>
#include "long90_layout.h"
#include "movie_mode.h"
#include "rec_state.h"
#if defined(R5_UHD_35) || defined(R5_UHD_LONG)
#include "uhd_record.h"
#endif

enum {
    STOCK_MS = 1799000,
    FRAME_BITS = 18,
    FRAME_MASK = (1u << FRAME_BITS) - 1u,
    RATE_SHIFT = FRAME_BITS,
    HEADER_BYTES = 4u << 20
};
_Static_assert(CAPACITY_VIDEO_ENTRIES < FRAME_MASK, "18-bit recording frame count");
_Static_assert(ATOMIC_LLONG_LOCK_FREE == 2, "native Cortex-A9 lock-free doubleword CAS required");
#ifdef R5_PAL_CAPACITY
/* The tested desktop MP4 demuxer loses this 48 kHz PCM track at
 * 357,913,941 samples. Request a normal close about 16.54 s in advance.
 * Only the real backing limits can reject a queued sample during drain. */
enum { PAL_PCM_CLOSE_MS = 124u * 60u * 1000u };
#endif

/* The GUI creates the upper take tag. A writer CAS can only publish into
 * that same take. A zero frame means the target was identified but has no
 * usable progress yet. FRAME_MASK is a latched refusal, never a real count. */
static _Atomic uint64_t observation, owner, reported_us;
static uint32_t generation, admitted, closing; /* GUI task only */

#ifdef R5_WRITER_RATE
/* These witnesses belong to one confirmed take. A 1 in sampled_bank means
 * that a sample of a supported writer-clock format reached the callback; a checked primary file/bank
 * pair is published only after its physical sample check allowed a write. */
static _Atomic uint64_t sampled_file, sampled_bank;

uint32_t capacity_sample_take(void)
{
    return atomic_load(&observation) >> 32;
}

static void note_sample_key(_Atomic uint64_t *key, uint32_t take, uint32_t value)
{
    uint64_t old = atomic_load(key);
    while (old >> 32 == take) {
        const uint32_t previous = (uint32_t)old;
        if (previous == value || previous == UINT32_MAX || (value == 1 && previous)) return;
        const uint32_t next = previous > 1 ? UINT32_MAX : value;
        if (atomic_compare_exchange_strong(key,&old,((uint64_t)take << 32) | next)) return;
    }
}

void capacity_note_5994_sample(uint32_t take, uintptr_t file, uintptr_t sample)
{
    if (!take) return;
    if (file) note_sample_key(&sampled_file,take,file);
    note_sample_key(&sampled_bank,take,sample ? sample : 1u);
}
#endif

#ifdef R5_WRITER_DIAGNOSTIC
#ifndef R5_CAPACITY_DIAGNOSTIC
#error The writer diagnostic requires the short recording profile
#endif
/* At entry each callback captures the take number. The two fields hold
 * independent high-water marks. Neither is an input to writer admission. */
static _Atomic uint64_t milestones;
static uint32_t trace_deadline; /* GUI task only; one frozen deadline per take */
#ifdef R5_EARLY_WRITER_DIAGNOSTIC
enum { TRACE_SNAPSHOT_MS = 5000, TRACE_BASE_SECONDS = 6,
       TRACE_UNCONFIRMED_MS = 31000, TRACE_MISSED_MS = 32000, TRACE_GRACE_MS = 250 };
#else
enum { TRACE_SNAPSHOT_MS = 35000, TRACE_BASE_SECONDS = 36 };
#endif

static void trace_note(uint32_t take, uint32_t writer_stage, uint32_t sample_stage)
{
    if (!take) return;
    uint64_t before = atomic_load(&milestones);
    while (before >> 32 == take) {
        const uint32_t writer = (uint32_t)before >> 2, sample = (uint32_t)before & 3u;
        const uint32_t w = writer > writer_stage ? writer : writer_stage;
        const uint32_t s = sample > sample_stage ? sample : sample_stage;
        if (w == writer && s == sample) break;
        const uint64_t after = ((uint64_t)take << 32) | (w << 2) | s;
        if (atomic_compare_exchange_strong(&milestones,&before,after)) break;
    }
}

uint32_t capacity_trace_sample_enter(void)
{
    const uint32_t take = atomic_load(&milestones) >> 32;
    trace_note(take,0,1);
    return take;
}

void capacity_trace_sample_accepted(uint32_t take)
{
    trace_note(take,0,2);
}

static uint32_t writer_trace_deadline(uint32_t take, uint32_t elapsed)
{
    if (elapsed < TRACE_SNAPSHOT_MS) return STOCK_MS;
    if (!trace_deadline) {
#ifdef R5_EARLY_WRITER_DIAGNOSTIC
        if (elapsed >= TRACE_SNAPSHOT_MS + 1000u) {
            trace_deadline = TRACE_MISSED_MS;
            return trace_deadline;
        }
#endif
        const uint64_t both = atomic_load(&milestones);
        if (both >> 32 != take) return elapsed;
        const uint32_t writer = (uint32_t)both >> 2, sample = (uint32_t)both & 3u;
        trace_deadline = (TRACE_BASE_SECONDS + 3u * writer + sample) * 1000u;
    }
    return trace_deadline;
}
#endif

static int valid(uintptr_t p, uint32_t length)
{
    return p && !(p & 3u) && p <= UINT32_MAX - length;
}

static uint32_t rate_code(uint32_t fps)
{
    switch (fps) {
    case 2500: return 1;
    case 2997: return 2;
    case 5994: return 3;
    default: return 0;
    }
}

static uint32_t frame_ms(uint32_t frames, uint32_t fps, int round_up)
{
    if (fps == 2500) return frames * 40u;
    const uint32_t ticks = frames * 1001u;
#ifdef R5_CAPACITY_DIAGNOSTIC
    /* Keep the divisor constant in this smaller build. It has no runtime
     * division library. Integer division by 60 is division by 30 then 2. */
    const uint32_t offset = round_up ? (fps == 2997 ? 29u : 59u) : 0u;
    const uint32_t at_30 = (ticks + offset) / 30u;
    return at_30 >> (fps != 2997);
#else
    if (fps == 2997) return (ticks + (round_up ? 29u : 0u)) / 30u;
    return (ticks + (round_up ? 59u : 0u)) / 60u;
#endif
}

static uint32_t clock_us(void)
{
    return ~video_word(0xc021000cu, 0);
}

void long90_rec_state(uint32_t old, uint32_t next, uint32_t lr)
{
    if (old == 3 && next == 3) return;
    atomic_store(&observation, 0);
#ifdef R5_WRITER_RATE
    atomic_store(&sampled_file,0);
    atomic_store(&sampled_bank,0);
#endif
#ifdef R5_WRITER_DIAGNOSTIC
    atomic_store(&milestones, 0);
    trace_deadline = 0;
#endif
    admitted = closing = 0;
    if (old == 2 && next == 3 && lr == REC_CONFIRMED_CALLER && generation < UINT32_MAX) {
        const uint64_t tag = (uint64_t)++generation << 32;
        atomic_store(&owner, tag);
        atomic_store(&reported_us, tag);
#ifdef R5_WRITER_RATE
        atomic_store(&sampled_file,tag);
        atomic_store(&sampled_bank,tag);
#endif
#ifdef R5_WRITER_DIAGNOSTIC
        atomic_store(&milestones, tag);
#endif
        atomic_store(&observation, tag);
    }
}

/* This same budget is used at the writer's actual sample entry. The GUI
 * starts an orderly close at a 900-row / 128 KiB reserve. Native samples
 * already queued for that close can use the reserve. The last 64 bytes in
 * the conservative header estimate cover all new rows from one sample. */
int capacity_tables_room(uintptr_t file, uint32_t rows, uint32_t bytes
#ifdef R5_PAL_CAPACITY
                         , uint32_t pal_cluster
#endif
)
{
    const uint32_t frames = video_word(file, 0x60), video_chunks = video_word(file, 0x64);
    const uint32_t sync = video_word(file, 0x68), last_ctts = video_word(file, 0x6c);
    const uint32_t deps = video_word(file, 0x70), timecode = video_word(file, 0x44);
    const uint32_t pcm_chunks = video_word(file, 0x48), stsc = video_word(file, 0x5c);
    if (frames >= CAPACITY_VIDEO_ENTRIES - rows ||
        video_chunks >= CAPACITY_VIDEO_ENTRIES - rows || deps >= CAPACITY_VIDEO_ENTRIES - rows ||
        last_ctts >= CAPACITY_CTTS_ROWS - rows - 1u ||
        timecode >= 108000u - rows || sync >= 108000u - rows ||
        pcm_chunks >= CAPACITY_PCM_CHUNKS - rows || stsc >= 4095u - rows ||
        video_word(file,0x40) || video_word(file,0x4c) ||
        video_word(file,0x50) || video_word(file,0x54)) return 0;
    /* Counters are all bounded above before performing 32-bit arithmetic.
     * The fixed allowance includes the observed metadata, thumbnail, and
     * padding to one 256 KiB V90 cluster (plus up to seven extra bytes). */
    const uint32_t header = 524288u + 4u*frames + 8u*(video_chunks+pcm_chunks+timecode)
                          + 4u*sync + deps + 8u*(last_ctts+1u) + 12u*stsc;
#ifdef R5_PAL_CAPACITY
    if (pal_cluster) {
        /* Replace the flat 512 KiB with 256 KiB of fixed metadata and a
         * complete free-box header. The recorded cluster is a validated
         * power of two. Checking raw <= floor(limit/cluster)*cluster is
         * equivalent to checking the cluster-rounded upper bound. Soft
         * close keeps 128 KiB after alignment; a queued hard append budgets
         * its maximum growth before alignment. All row counts are bounded. */
        uint32_t upper = header - (256u << 10) + 8u;
        uint32_t limit = HEADER_BYTES;
        if (rows) limit -= bytes;
        else upper += bytes;
        return upper <= (limit & ~(pal_cluster-1u));
    }
#endif
    return header < HEADER_BYTES - bytes;
}

/* Distinguish a target writer with unavailable memory from an unrelated
 * camera mode. No pointer is passed from the writer to the GUI timer. */
static uint32_t inspect_writer(uintptr_t ctx, uint32_t fps, uint32_t *rate
#ifdef R5_WRITER_RATE
                               , uint32_t take
#endif
#ifdef R5_WRITER_DIAGNOSTIC
                               , uint32_t *stage
#endif
)
{
    const uintptr_t writer = video_word(ctx, 0x24d0);
    if (!valid(writer,0x24) || video_word(writer,0) != 1) return 0;
    const uintptr_t priv = video_word(writer,0x20);
    if (!valid(priv,0xc78) || video_word(priv,0x94) != 1 || video_word(priv,0x154)) return 0;
    const uintptr_t param = video_word(priv,0x134);
    const uint32_t format_rate = capacity_format_rate(param);
#ifdef R5_EARLY_WRITER_DIAGNOSTIC
    /* Compare the target sample format and the GUI independently. A
     * mismatch may advance the trace but cannot admit this writer. */
    *stage = format_rate == 5994 ? (fps == 5994 ? 7u : 6u) : 5u;
#elif defined(R5_WRITER_DIAGNOSTIC)
    *stage = 5;
#endif
#ifdef R5_WRITER_RATE
    if (!capacity_gui_allows(fps,format_rate)) return 0;
    fps = format_rate;
#else
    if (format_rate != fps) return 0;
#endif
    *rate = rate_code(fps);
#if defined(R5_WRITER_DIAGNOSTIC) && !defined(R5_EARLY_WRITER_DIAGNOSTIC)
    *stage = 6;
#endif
    const uintptr_t file = video_word(priv,0x13c);
    if (!long90_granted(priv) || !valid(file,0xb8) || !capacity_cluster_ok(param) ||
        !capacity_cluster_ok(video_word(priv,0x138)) ||
        video_word(priv,0x6c0) || video_word(priv,0x6c4) || video_word(priv,0x6c8) ||
        video_word(priv,0x6d4) || !video_word(priv,0x198) || !video_word(priv,0x19c)) return 0;
#ifdef R5_PAL_CAPACITY
    const uint32_t cluster = fps==2500 ? capacity_pal_pair_cluster(priv) : 0;
    if (fps==2500 && !cluster) return 0;
    if (!capacity_tables_room(file,CAPACITY_CLOSE_ROWS,CAPACITY_CLOSE_BYTES,cluster)) return FRAME_MASK;
#else
    if (!capacity_tables_room(file,CAPACITY_CLOSE_ROWS,CAPACITY_CLOSE_BYTES)) return FRAME_MASK;
#endif
#ifdef R5_WRITER_RATE
    if (capacity_writer_clock(fps)) {
        const uintptr_t sample = video_word(priv,0x144);
        const uint64_t tag = (uint64_t)take << 32;
        if (capacity_format_rate(video_word(priv,0x138)) != fps ||
#ifdef R5_PAL_CAPACITY
            (fps == 5994 && !capacity_primary_5994(param,file,sample)) ||
#else
            !capacity_primary_5994(param,file,sample) ||
#endif
            atomic_load(&sampled_file) != (tag | file) ||
            atomic_load(&sampled_bank) != (tag | capacity_sample_key(sample,fps))) return 0;
    }
#endif

    const uint32_t frames = video_word(file,0x60);
    const uint32_t chunks = video_word(file,0x48), video_chunks = video_word(file,0x64);
    if (!frames || !chunks || !video_chunks || !video_word(file,0x5c) ||
        video_word(file,0x6c) >= frames || chunks > frames || video_chunks > frames ||
        video_word(file,0x44) > frames || video_word(file,0x68) > frames ||
        video_word(file,0x70) > frames) return 0;
    const uint32_t audio_ms = video_word(file,0x58) / 48u;
#ifdef R5_PAL_CAPACITY
    if (fps == 2500 && audio_ms >= PAL_PCM_CLOSE_MS) return FRAME_MASK;
#endif
    const uint32_t video_ms = frame_ms(frames,fps,0);
    return audio_ms + 2500u >= video_ms && video_ms + 2500u >= audio_ms ? frames : 0;
}

uint32_t split_requested(uintptr_t ctx, uint32_t high, uint32_t low, uint32_t used)
{
    (void)used;
    uint64_t previous = atomic_load(&observation);
    if (!previous || !valid(ctx,0x24d4) || video_word(REC_STATE_WORD,0) != 3) {
#ifdef R5_WRITER_DIAGNOSTIC
        trace_note(previous >> 32,1,0);
#endif
        return 0;
    }
    const uint32_t take = (uint32_t)(previous >> 32);
#if defined(R5_UHD_35) || defined(R5_UHD_LONG)
    if (!(previous & (3u << RATE_SHIFT))) uhd_write_complete(take,ctx,high,low);
#endif
    const uint64_t tag = (uint64_t)take << 32;
    uint32_t rate = 0, frames = 0;
    const uint32_t fps = capacity_gui_rate();
#ifdef R5_WRITER_DIAGNOSTIC
    uint32_t stage = 1;
    if (fps && high == UINT32_MAX && low == UINT32_MAX &&
        !*(volatile const uint8_t *)(ctx+0x2394)) {
        stage = 4;
        frames = inspect_writer(ctx,fps,&rate,&stage);
    } else if (fps) {
        stage = (high == UINT32_MAX && low == UINT32_MAX) ? 3 : 2;
    }
#ifdef R5_EARLY_WRITER_DIAGNOSTIC
    trace_note(take, stage, 0);
#else
    trace_note(take, fps == 5994 ? stage : 1, 0);
#endif
#else
    if (fps && high == UINT32_MAX && low == UINT32_MAX &&
        !*(volatile const uint8_t *)(ctx+0x2394))
#ifdef R5_WRITER_RATE
        frames = inspect_writer(ctx,fps,&rate,take);
#else
        frames = inspect_writer(ctx,fps,&rate);
#endif
#endif
    if (!rate && !(previous & (3u << RATE_SHIFT))) return 0;

    uint64_t first = tag;
    atomic_compare_exchange_strong(&owner, &first, tag | ctx);
    if ((uint32_t)(first >> 32) != take) return 0;
    /* Both the timestamp and owner are tagged too: a writer preempted by a
     * fresh take cannot claim its context or refresh its age. */
    uint64_t stamp = atomic_load(&reported_us);
    do {
        if ((uint32_t)(stamp >> 32) != take) return 0;
    } while (!atomic_compare_exchange_strong(&reported_us, &stamp, tag | clock_us()));
    do {
        const uint32_t before_rate = ((uint32_t)previous >> RATE_SHIFT) & 3u;
        if ((uint32_t)(previous >> 32) != take || (previous & FRAME_MASK) == FRAME_MASK) break;
        if ((first != tag && first != (tag | ctx)) || (before_rate && rate != before_rate)) {
            frames = FRAME_MASK;
            if (before_rate) rate = before_rate;
        }
        const uint64_t next = tag | (rate << RATE_SHIFT) | frames;
        if (atomic_compare_exchange_strong(&observation, &previous, next)) break;
    } while (1);
    return 0; /* use Canon's file byte limit */
}

uint32_t probe_duration(uint32_t limit, uint32_t elapsed)
{
    if (limit != STOCK_MS || video_word(REC_STATE_WORD,0) != 3) return limit;
    if (closing) return elapsed;
    const uint64_t seen = atomic_load(&observation);
#if defined(R5_UHD_35) || defined(R5_UHD_LONG)
    const uint32_t uhd_limit = uhd_duration(seen >> 32, elapsed);
    if (uhd_limit) {
        if (uhd_limit == elapsed) closing = 1;
        return uhd_limit;
    }
#endif
#ifdef R5_EARLY_WRITER_DIAGNOSTIC
    /* All encoded stops precede the 30 s admission decision. Keep physical
     * writer refusals and the normal file, battery and temperature handlers. */
    if ((seen & FRAME_MASK) == FRAME_MASK) goto close;
    const uint32_t take = (uint32_t)(seen >> 32);
    if (!capacity_gui_rate()) return limit;
    uint32_t deadline = trace_deadline;
    if (!deadline) {
        deadline = take ? writer_trace_deadline(take,elapsed) : TRACE_UNCONFIRMED_MS;
    }
    /* A missed tick must not masquerade as the next pair in the table. */
    if (deadline != TRACE_MISSED_MS && elapsed >= deadline + TRACE_GRACE_MS) {
        deadline = trace_deadline = TRACE_MISSED_MS;
    }
    if (elapsed < deadline) return limit;
#else
    const uint32_t rate = ((uint32_t)seen >> RATE_SHIFT) & 3u, frames = (uint32_t)seen & FRAME_MASK;
    if (!rate) {
#ifdef R5_WRITER_RATE
        const uint64_t witness = atomic_load(&sampled_bank);
        if (elapsed >= 30000u && (uint32_t)witness && witness >> 32 == seen >> 32) goto close;
#elif defined(R5_WRITER_DIAGNOSTIC)
        const uint32_t fps = capacity_gui_rate();
        uint32_t stop_ms = (seen >> 32) ? 35000u : 45000u;
        if (fps == 5994)
            stop_ms = (seen >> 32) ? writer_trace_deadline(seen >> 32,elapsed) : 59000u;
        if (fps && elapsed >= stop_ms) goto close;
#elif defined(R5_CAPACITY_DIAGNOSTIC)
        /* Distinguish a confirmed take with no writer report (35 s) from
         * one where the GUI timer ran without the REC confirmation (45 s). */
        const uint32_t stop_ms = (seen >> 32) ? 35000u : 45000u;
        if (elapsed >= stop_ms && capacity_gui_rate()) goto close;
#endif
        return limit;
    }
    if (frames == FRAME_MASK) goto close;
    if (elapsed < 30000u) return limit;
    uint32_t fps = capacity_gui_rate();
#ifdef R5_WRITER_RATE
    if (rate == rate_code(5994) && fps) fps = 5994;
#ifdef R5_PAL_CAPACITY
    if (rate == rate_code(2500) && fps) fps = 2500;
#endif
#endif
    const uint64_t stamp = atomic_load(&reported_us);
    if (!frames || seen >> 32 != stamp >> 32 || rate != rate_code(fps) ||
        clock_us() - (uint32_t)stamp >= 4500000u) goto close;
    const uint32_t media_ms = frame_ms(frames, fps, 0);
    if (media_ms > elapsed + 2500u || media_ms + (admitted ? 5500u : 2500u) < elapsed) goto close;
    /* An unidentified start must not become an extended take much later. */
    if (!admitted && elapsed > 32500u) goto close;
    admitted = 1;
#ifdef R5_WRITER_DIAGNOSTIC
    const uint32_t deadline = fps == 5994 ? writer_trace_deadline(seen >> 32,elapsed) : 40000u;
#elif defined(R5_CAPACITY_DIAGNOSTIC)
    const uint32_t deadline = 40000u;
#elif defined(R5_PAL_CAPACITY)
    const uint32_t deadline = fps == 2500 ? PAL_PCM_CLOSE_MS :
                              frame_ms(CAPACITY_VIDEO_ENTRIES-CAPACITY_CLOSE_ROWS, fps, 1);
#else
    const uint32_t deadline = frame_ms(CAPACITY_VIDEO_ENTRIES-CAPACITY_CLOSE_ROWS, fps, 1);
#endif
    if (elapsed < deadline) return deadline;
#endif
close:
    closing = 1;
    return elapsed;
}
