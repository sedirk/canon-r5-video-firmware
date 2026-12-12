#include "r5_uhd_trial.h"

#include <stddef.h>

#define CLUSTER_BYTES (512u * 1024u)
#ifdef R5_UHD_LONG
#define HEADER_WORK_BYTES UHD_HEADER_BYTES
#define TRIAL_DEADLINE(s) r5_uhd_deadline(s)
#else
#define HEADER_WORK_BYTES (4u * 1024u * 1024u)
#define TRIAL_DEADLINE(s) 2100000u
#endif
#define HEADER_CLOSE_RESERVE (128u * 1024u)
#define FIXED_HEADER_ALLOWANCE (256u * 1024u)
#define CLOSE_ROWS 900u
#define STOCK_LIMIT_MS 1799000u
#define FIRST_POLL_WINDOW_MS 2000u
#define MEDIA_CLOCK_TOLERANCE_MS 2500u

#ifdef R5_UHD_LONG
uint32_t r5_cf_rate(uint32_t num, uint32_t den)
{
    /* The native recorder reports 24020/1001 and 25030/1001 for its
     * integer 24 and 25 selections. Keep 24000/1001 distinct from 24. */
    if (den == 1001u) {
        switch (num) {
        case 24000u: return 2398u;
        case 24020u: return 2400u;
        case 25030u: return 2500u;
        case 30000u: return 2997u;
        case 50050u: return 5000u;
        case 60000u: return 5994u;
        }
    } else if (den == 1000u) {
        if (num == 24000u) return 2400u;
        if (num == 25000u) return 2500u;
        if (num == 50000u) return 5000u;
    }
    return 0;
}

/* The controller, both sample descriptions and the clock all use this
 * same set of ordinary MP4 geometries. No HFR or time-lapse modes. */
r5_uhd_codec r5_cf_mp4(uint32_t w, uint32_t h, uint32_t rate)
{
    if (rate != 2398 && rate != 2400 && rate != 2500 && rate != 2997 &&
        rate != 5000 && rate != 5994) return R5_UHD_OTHER;
    if (rate == 2400 && w != 4096 && w != 8192) return R5_UHD_OTHER;
    if (w == 1920 && h == 1080) return R5_CF_FHD_AVC;
    if (w == 3840 && h == 2160) return R5_UHD_AVC;
    if (w == 4096 && h == 2160) return R5_DCI_AVC;
    if (rate <= 2997 && h == 4320) {
        if (w == 7680) return R5_UHD_HEVC;
        if (w == 8192) return R5_DCI_HEVC;
    }
    return R5_UHD_OTHER;
}

bool r5_cf_block(r5_uhd_codec codec, uint32_t bytes)
{
    /* 30 and 60 Mb/s FHD reach 21 and 43 allocation units respectively
     * in the stock writer. Verify the grant, never resize media buffers. */
    return bytes == (32u << 20) ||
           (codec == R5_CF_FHD_AVC && (bytes == 21u*CLUSTER_BYTES || bytes == 43u*CLUSTER_BYTES));
}
#endif

static bool format_supported(const r5_uhd_observation *s)
{
    if (s->active_bank >= 2u || !s->single_cfexpress_exfat || !s->stereo_pcm16_48000 ||
        s->cluster_bytes != CLUSTER_BYTES)
        return false;
#ifdef R5_UHD_LONG
    if (s->codec == R5_UHD_CRAW)
        return s->rate_num == 30000u && s->rate_den == 1001u && s->width == 8192u && s->height == 4320u &&
               s->media_bytes >= (s->standard_crm ? 9000000ull : 6000000ull) * s->crm.video_frames &&
               s->media_bytes <= (s->standard_crm ? 13000000ull : 8500000ull) * s->crm.video_frames;
    return s->standard_ipb_sdr_8bit && s->codec != R5_UHD_OTHER &&
           s->codec == r5_cf_mp4(s->width, s->height, r5_cf_rate(s->rate_num, s->rate_den));
#else
    if (s->rate_num != 30000u || s->rate_den != 1001u) return false;
    if (s->codec == R5_UHD_CRAW)
        return s->standard_crm && s->width == 8192u && s->height == 4320u;
    return s->standard_ipb_sdr_8bit &&
           ((s->codec == R5_UHD_AVC && s->width == 3840u && s->height == 2160u) ||
            (s->codec == R5_UHD_HEVC && s->width == 7680u && s->height == 4320u));
#endif
}

static bool bank_fits(const r5_uhd_index_bank *b, r5_single_tables stock, uint32_t workspace)
{
    if (b->grant.common_entries < stock.common_entries || b->grant.ctts_rows < stock.ctts_rows ||
        b->grant.pcm_stsc_bytes < stock.pcm_stsc_bytes)
        return false;
    uint32_t common = b->video_chunks;
    const uint32_t other[] = {b->sync_samples, b->dependencies, b->pcm_chunks, b->timecode_chunks};
    for (size_t i = 0; i < sizeof(other) / sizeof(other[0]); ++i)
        if (other[i] > common)
            common = other[i];
#ifdef R5_UHD_LONG
    if (b->frames >= UHD_INDEX_ROWS - CLOSE_ROWS || common >= UHD_INDEX_ROWS - CLOSE_ROWS ||
        b->ctts_rows >= UHD_INDEX_ROWS - CLOSE_ROWS || b->pcm_chunks >= UHD_SOUND_CHUNKS - CLOSE_ROWS ||
        b->timecode_chunks >= 108000u - CLOSE_ROWS || b->sync_samples >= 108000u - CLOSE_ROWS ||
        b->pcm_stsc_rows >= 4095u - CLOSE_ROWS) return false;
#else
    const r5_single_usage used = {b->frames, common, b->ctts_rows, b->pcm_stsc_rows, 0};
    const r5_single_usage reserve = {CLOSE_ROWS, CLOSE_ROWS, CLOSE_ROWS, CLOSE_ROWS, 0};
    if (r5_single_poll(R5_SINGLE_35_MIN, 0, &used, &reserve) != R5_SINGLE_CONTINUE)
        return false;
#endif
    /* Fixed boxes in the source profiles occupy <70 KiB. Use the existing
     * 256 KiB metadata allowance. An eight-byte free-box header also covers
     * a shorter file ending in the final seven bytes of any cluster. */
    uint64_t upper = FIXED_HEADER_ALLOWANCE + 8u + 4ull * b->frames + 4ull * b->sync_samples +
                     b->dependencies + 12ull * b->pcm_stsc_rows +
                     8ull * ((uint64_t)b->video_chunks + b->ctts_rows + b->pcm_chunks + b->timecode_chunks);
    uint32_t aligned_limit = ((workspace - HEADER_CLOSE_RESERVE) / CLUSTER_BYTES) * CLUSTER_BYTES;
    return upper <= aligned_limit;
}

static bool resources_available(const r5_uhd_observation *s)
{
    if (s->codec == R5_UHD_CRAW) {
#ifdef R5_UHD_LONG
        /* Keep seven full groups for a stale observation, a timer tick and
         * the closing queue. Queued samples use the native 7200 groups. */
        if (s->crm.video_frames >= 107895u) return false;
        for (unsigned i=0; i<4; ++i)
            if (s->crm.occupied_chunks[i] > 7193u) return false;
#endif
        return r5_crm_trial_room(&s->crm);
    }
    if (!s->both_banks_verified || s->header_workspace_bytes < HEADER_WORK_BYTES ||
        (s->mux_blocks != 2u && s->mux_blocks != 3u) ||
        s->registered_mux_blocks != s->mux_blocks ||
#ifdef R5_UHD_LONG
        !r5_cf_block(s->codec, s->bytes_per_mux_block))
#else
        s->bytes_per_mux_block != (32u << 20))
#endif
        return false;
    const r5_uhd_index_bank *active = &s->banks[s->active_bank];
    if (!active->frames || !active->video_chunks || !active->pcm_chunks || !active->ctts_rows ||
        !active->timecode_chunks || !active->pcm_stsc_rows || !active->sync_samples ||
        active->video_chunks > active->frames || active->ctts_rows > active->frames ||
        active->sync_samples > active->frames || active->dependencies > active->frames)
        return false;
#ifdef R5_UHD_LONG
    const r5_single_tables stock = {UHD_INDEX_ROWS, UHD_INDEX_ROWS, 32768u};
#else
    const r5_single_tables stock = r5_single_plan_for(R5_SINGLE_STOCK, 0).tables;
#endif
    return bank_fits(&s->banks[0], stock, s->header_workspace_bytes) &&
           bank_fits(&s->banks[1], stock, s->header_workspace_bytes);
}

static bool current(const r5_uhd_observation *s, uint64_t take_id)
{
    return s && take_id && s->take_id == take_id && s->volume_id && s->file_id && s->current_writer_callback &&
           s->native_recording_ok;
}

/* Only called after validating the codec and bank. Remember complete samples
 * before the deadline too, so a rollback on the first extended poll is visible. */
static bool record_progress(r5_uhd_trial *t, const r5_uhd_observation *s, uint32_t elapsed_ms)
{
    const uint32_t frames = s->codec == R5_UHD_CRAW ? s->crm.video_frames : s->banks[s->active_bank].frames;
    if (!frames || !s->pcm_samples_per_channel || !s->media_bytes ||
        s->media_bytes < t->last_media_bytes || frames < t->last_video_frames ||
        s->pcm_samples_per_channel < t->last_pcm_samples)
        return false;
    if ((frames > t->last_video_frames || s->pcm_samples_per_channel > t->last_pcm_samples) &&
        s->media_bytes == t->last_media_bytes)
        return false;
    /* Integer video ticks per millisecond, never a truncated fps value. */
#ifdef R5_UHD_LONG
    const uint64_t video = (uint64_t)frames * s->rate_den * 1000u;
    const uint32_t ticks = s->rate_num;
#else
    const uint64_t video = (uint64_t)frames * 1001u;
    const uint32_t ticks = 30u;
#endif
    const uint64_t elapsed = (uint64_t)elapsed_ms * ticks;
    const uint64_t delta = video >= elapsed ? video - elapsed : elapsed - video;
    const uint64_t pcm = s->pcm_samples_per_channel;
    const uint64_t expected_pcm = (uint64_t)elapsed_ms * 48u;
    const uint64_t audio_delta = pcm >= expected_pcm ? pcm - expected_pcm : expected_pcm - pcm;
    if (delta > ticks * MEDIA_CLOCK_TOLERANCE_MS || audio_delta > 48u * MEDIA_CLOCK_TOLERANCE_MS)
        return false;
    t->last_video_frames = frames;
    t->last_media_bytes = s->media_bytes;
    t->last_pcm_samples = s->pcm_samples_per_channel;
    return true;
}

r5_uhd_trial r5_uhd_trial_begin(uint64_t take_id, uint32_t elapsed_ms, const r5_uhd_observation *s)
{
    r5_uhd_trial t = {0};
    if (elapsed_ms < STOCK_LIMIT_MS && current(s, take_id) && format_supported(s)) {
        t.take_id = take_id;
        t.volume_id = s->volume_id;
        t.file_id = s->file_id;
        t.active_bank = s->active_bank;
        t.codec = s->codec;
#ifdef R5_UHD_LONG
        t.rate_num = s->rate_num;
        t.rate_den = s->rate_den;
        t.standard_crm = s->standard_crm;
#endif
        t.last_poll_ms = elapsed_ms;
        /* The first observation can precede the first complete group. */
        (void)record_progress(&t, s, elapsed_ms);
    }
    return t;
}

r5_single_action r5_uhd_trial_poll(r5_uhd_trial *t, uint32_t elapsed_ms, const r5_uhd_observation *s)
{
    return r5_uhd_trial_poll_at(t, elapsed_ms, elapsed_ms, s);
}

r5_single_action r5_uhd_trial_poll_at(r5_uhd_trial *t, uint32_t elapsed_ms, uint32_t observed_ms,
                                     const r5_uhd_observation *s)
{
    if (!t || !t->take_id)
        return R5_SINGLE_STOCK_TIMING;
    if (t->action != R5_SINGLE_STOCK_TIMING && t->action != R5_SINGLE_CONTINUE)
        return t->action;
    bool current_take = observed_ms <= elapsed_ms && current(s, t->take_id) && elapsed_ms >= t->last_poll_ms &&
                        s->volume_id == t->volume_id && s->file_id == t->file_id &&
                        s->active_bank == t->active_bank && s->codec == t->codec && format_supported(s);
#ifdef R5_UHD_LONG
    current_take = current_take && t->rate_num == s->rate_num && t->rate_den == s->rate_den &&
                   t->standard_crm == s->standard_crm;
#endif
    if (elapsed_ms < STOCK_LIMIT_MS && t->action == R5_SINGLE_STOCK_TIMING) {
        if (current_take) {
            t->last_poll_ms = elapsed_ms;
            if (!record_progress(t, s, observed_ms) && t->last_video_frames)
                t->take_id = 0;
        } else if (s)
            t->take_id = 0;
        return R5_SINGLE_STOCK_TIMING;
    }
    const bool extended = t->action == R5_SINGLE_CONTINUE;
    if (!current_take)
        t->action = extended ? R5_SINGLE_STOP_NO_OBSERVATION : R5_SINGLE_STOCK_TIMING;
    else if (elapsed_ms >= TRIAL_DEADLINE(s) || (!extended && elapsed_ms > STOCK_LIMIT_MS + FIRST_POLL_WINDOW_MS))
        t->action = extended ? R5_SINGLE_STOP_TIME : R5_SINGLE_STOCK_TIMING;
    else if (!resources_available(s))
        t->action = extended ? R5_SINGLE_STOP_CAPACITY : R5_SINGLE_STOCK_TIMING;
    else if (!record_progress(t, s, observed_ms))
        t->action = extended ? R5_SINGLE_STOP_NO_OBSERVATION : R5_SINGLE_STOCK_TIMING;
    else
        t->action = R5_SINGLE_CONTINUE;
    if (t->action == R5_SINGLE_STOCK_TIMING)
        t->take_id = 0; /* Original limit was reached without qualifying for extension. */
    t->last_poll_ms = elapsed_ms;
    return t->action;
}
