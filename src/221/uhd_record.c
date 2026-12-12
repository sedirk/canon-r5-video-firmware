/* SPDX-License-Identifier: GPL-2.0-or-later
 * Ordinary recording, single primary file, card A. Only the existing write
 * completion callback follows movie objects. The GUI sees copied values.
 */
#include <stdatomic.h>
#include "uhd_record.h"
#include "long90_layout.h"
#include "movie_mode.h"
#include "mp4_snapshot.h"
#include "crx_snapshot.h"
#include "../r5_uhd_trial.h"

enum { STOCK_MS = 1799000u, TARGET_MS = 2100000u };
typedef struct {
    r5_uhd_observation sample;
    uint32_t stamp;
    uintptr_t recorder;
    bool refused;
} report;

/* Neither callback waits for the other task. A busy GUI keeps its previous
 * bounded-age copy. Never reset shared data from the REC transition. */
static _Atomic uint32_t busy;
static report published;
static r5_uhd_observation scratch;
static report cached;             /* GUI only */
static r5_uhd_trial trial;        /* GUI only */
static uint32_t started;          /* GUI only, includes terminal refusals */

static uint32_t now_us(void)
{
    return ~video_word(0xc021000cu, 0);
}

static bool valid(uintptr_t p, uint32_t size)
{
    return p && !(p & 3u) && p <= UINT32_MAX - size;
}

/* The recorder's mode after SetInstanceInfo can differ from the compact
 * menu descriptor. In particular, CRX starts with GOP code 7 and runs at 6. */
static r5_uhd_codec mode(uintptr_t ctx)
{
    const uint32_t size = video_word(ctx, 0x214);
#ifdef R5_UHD_LONG
    if (size != 0 && size != 3 && size != 5 && size != 8 && size != 9 && size != 10)
        return R5_UHD_OTHER;
#else
    if (size != 5 && size != 9 && size != 10) return R5_UHD_OTHER;
#endif
    const uintptr_t gui = video_word(0x171dc, 0);
    if (!valid(gui, 0x1e00) || video_word(gui, 0x90) || video_word(gui, 0xf9c) ||
        video_word(0x171dc, 0) != gui) return R5_UHD_OTHER;
#ifdef R5_UHD_LONG
    uint32_t rate = video_word(ctx, 0x220);
    if ((size == 10 && rate != 2997) ||
        video_word(ctx, 0x24c) > (size == 10 ? 1u : 0u) ||
#else
    if (video_word(ctx, 0x220) != 2997 || video_word(ctx, 0x24c) ||
#endif
        video_word(ctx, 0x24d8) || video_word(ctx, 0x251c) ||
        video_word(ctx, 0x2524) || video_word(ctx, 0x2530) ||
        video_word(ctx, 0x208) != 1) return R5_UHD_OTHER;
    const uint32_t stream = video_word(ctx, 0x254), gop = video_word(ctx, 0x20c);
    const uint32_t scene = video_word(ctx, 0x2374);
    if (size == 10)
        return stream == 3 && gop == 6 && scene == 12 ? R5_UHD_CRAW : R5_UHD_OTHER;
    if (stream != 1 || gop != 3 || scene || video_word(ctx, 0x258) != 8 ||
        video_word(ctx, 0x2320) || video_word(ctx, 0x2328)) return R5_UHD_OTHER;
#ifdef R5_UHD_LONG
    const uint32_t w = video_word(ctx, 0x240), h = video_word(ctx, 0x244);
    if (video_word(ctx, 0x268) != 1 ||
        !((size == 0 && w == 1920) || (size == 3 && w == 4096) || (size == 5 && w == 3840) ||
          (size == 8 && w == 8192) || (size == 9 && w == 7680))) return R5_UHD_OTHER;
    return r5_cf_mp4(w, h, rate);
#else
    return size == 5 ? R5_UHD_AVC : R5_UHD_HEVC;
#endif
}

#ifdef R5_UHD_LONG
/* At header allocation the private movie parameters aren't initialized yet.
 * Observe only the primary callback owner, then verify both real parameter
 * blocks and writer grants before assigning a single extended table. */
uint32_t uhd_header_bytes(uintptr_t priv, unsigned slot)
{
    const uint32_t fallback = 4u << 20;
    const uintptr_t resources = video_word(0x17b30,0);
    if (!valid(resources,0x128) || !valid(priv,0xcf0) || slot>1 ||
        video_word(priv,0xba8)!=0xe036f9e9u)
        return fallback;
    const uintptr_t ctx = video_word(priv,0xbac), arena = video_word(resources,0x124);
    if (!valid(ctx,0x25a8) || !valid(arena,16) || video_word(arena,0)!=0x77724350u ||
        video_word(arena,8)!=0x118ba2c0u || video_word(arena,12)!=0x6803b000u ||
        video_word(arena,4)>0x118ba2c0u-(slot ? 135u : 144u)*1048576u)
        return fallback;
    const uintptr_t owner=video_word(ctx,0x24d0);
    if (!valid(owner,0x24) || video_word(owner,0x20)!=priv || video_word(owner,0x1c))
        return fallback;
    const r5_uhd_codec codec = mode(ctx);
    if (codec==R5_UHD_OTHER || codec==R5_UHD_CRAW || video_word(ctx,0x24e8)!=1 ||
        video_word(ctx,0x24f8)!=1 || video_word(priv,0x6d0)) return fallback;
    if (slot && video_word(priv,0x1a4)-video_word(priv,0x198)!=UHD_HEADER_BYTES)
        return fallback;
    return UHD_HEADER_BYTES;
}

uint32_t uhd_header_limit(uintptr_t priv)
{
    if (valid(priv,0xcf0)) {
        const uintptr_t a=video_word(priv,0x198), b=video_word(priv,0x19c);
        if (valid(a,UHD_HEADER_BYTES) && valid(b,UHD_HEADER_BYTES) &&
            video_word(priv,0x1a4)==a+UHD_HEADER_BYTES &&
            video_word(priv,0x1a8)==b+UHD_HEADER_BYTES)
            return UHD_HEADER_BYTES;
    }
    return 4u << 20;
}
#endif

void uhd_write_complete(uint32_t take, uintptr_t ctx, uint32_t high, uint32_t low)
{
    if (!take || !valid(ctx, 0x25a8) || atomic_exchange(&busy, 1)) return;
    if (capacity_sample_take() != take) goto done;
    const bool bound = published.sample.take_id == take;
    if (bound && published.refused) goto done;
    const r5_uhd_codec codec = mode(ctx);
    if (codec == R5_UHD_OTHER || high != UINT32_MAX || low != UINT32_MAX ||
        *(const volatile uint8_t *)(ctx + 0x2394)) goto reject;
    const uintptr_t writer = video_word(ctx, 0x24d0);
    const bool raw = codec == R5_UHD_CRAW;
    if (!valid(writer, 0x24) || video_word(writer, 0) != (raw ? 2u : 1u) ||
        video_word(writer, 0x1c)) goto reject;
    const uintptr_t priv = video_word(writer, 0x20);
    if (!valid(priv, raw ? 0x5820 : 0xc78)) goto reject;
    /* Identity is local to the take, never a claimed filesystem serial. */
    const uint64_t owner = ((uint64_t)writer << 32) | priv;
#ifdef R5_UHD_LONG
    const bool standard = raw && !video_word(ctx,0x24c);
    const uint32_t rate = video_word(ctx,0x220);
    if (bound && (standard != published.sample.standard_crm ||
                  rate != r5_cf_rate(published.sample.rate_num,published.sample.rate_den))) goto reject;
#endif
    if (bound && (published.recorder != ctx || owner != published.sample.volume_id ||
                  codec != published.sample.codec)) goto reject;
    /* A callback can arrive in the middle of an interleave group. A failed
     * read cannot refresh a previous report or publish a partial update. */
    scratch = (r5_uhd_observation){0};
    if (!(raw ? r5_crx_snapshot(priv, &scratch) : r5_mp4_snapshot(priv, &scratch))) {
        if (bound && !(raw ? r5_crx_same_file(priv, &published.sample) :
                              r5_mp4_same_file(priv, &published.sample))) goto reject;
        goto done;
    }
#ifdef R5_UHD_LONG
    if (scratch.standard_crm != standard || r5_cf_rate(scratch.rate_num,scratch.rate_den) != rate ||
        (bound && (scratch.rate_num != published.sample.rate_num ||
                   scratch.rate_den != published.sample.rate_den))) goto reject;
#endif
    if (scratch.codec != codec || scratch.active_bank != 0 ||
        video_word(ctx, 0x24d0) != writer || video_word(writer, 0x20) != priv ||
        (bound && (published.sample.file_id != scratch.file_id ||
                   scratch.media_bytes < published.sample.media_bytes ||
                   scratch.pcm_samples_per_channel < published.sample.pcm_samples_per_channel ||
                   scratch.banks[0].frames < published.sample.banks[0].frames ||
                   scratch.crm.video_frames < published.sample.crm.video_frames))) goto reject;
    if (!scratch.pcm_samples_per_channel ||
        !(raw ? scratch.crm.video_frames : scratch.banks[0].frames)) goto done;
    scratch.take_id = take;
    scratch.volume_id = owner;
    scratch.current_writer_callback = true;
    scratch.native_recording_ok = true;
    scratch.single_cfexpress_exfat = true;
    published.sample = scratch;
    published.recorder = ctx;
    published.stamp = now_us();
    published.refused = false;
    goto done;
reject:
    if (bound) published.refused = true;
done:
    atomic_store(&busy, 0);
}

uint32_t uhd_duration(uint32_t take, uint32_t elapsed)
{
    if (!take || (elapsed < 5000u && started != take)) return 0;
    if (!atomic_exchange(&busy, 1)) {
        if (published.sample.take_id == take) cached = published;
        atomic_store(&busy, 0);
    }
    const r5_uhd_observation *s = &cached.sample;
    if (s->take_id != take) return 0;
    const uint32_t age = now_us() - cached.stamp;
#ifdef R5_UHD_LONG
    const uint32_t freshness = s->codec == R5_UHD_CRAW ? 1000000u :
        (s->codec == R5_UHD_HEVC || s->codec == R5_DCI_HEVC) ? 2000000u : 4500000u;
#else
    const uint32_t freshness = s->codec == R5_UHD_AVC ? 4500000u : 2000000u;
#endif
    const bool valid_sample = !cached.refused && age < freshness && age / 1000u <= elapsed;
    const uint32_t observed = valid_sample ? elapsed - age / 1000u : elapsed;
    if (started != take) {
        if (elapsed >= STOCK_MS) return elapsed;
        if (!valid_sample) return 0;
        trial = r5_uhd_trial_begin(take, observed, s);
        started = take;
    }
    const r5_single_action action = r5_uhd_trial_poll_at(&trial, elapsed, observed,
                                                        valid_sample ? s : 0);
#ifdef R5_UHD_LONG
    if (action == R5_SINGLE_CONTINUE) return r5_uhd_deadline(s);
#else
    if (action == R5_SINGLE_CONTINUE) return TARGET_MS;
#endif
    /* Canon compares for equality. An overdue or failed extension must
     * request normal closure on this very event, including a missed tick. */
    return action == R5_SINGLE_STOCK_TIMING && elapsed < STOCK_MS ? STOCK_MS : elapsed;
}
