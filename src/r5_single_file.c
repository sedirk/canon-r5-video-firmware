#include "r5_single_file.h"

#include <stddef.h>

#define MOOV_BYTES (4u * 1024u * 1024u)

static const r5_single_tables stock = {108000u, 72000u, 32768u};
/* 108800 frames at 30000/1001 covers the target and an extra 31.29s.
 * A new CTTS run for every frame fits. An 8191-row PCM map still needs
 * a live bound because the number of runs depends on actual chunking. */
static const r5_single_tables hour = {108800u, 108800u, 65536u};

static bool extended(r5_single_profile profile)
{
    return profile == R5_SINGLE_35_MIN || profile == R5_SINGLE_59M59S;
}

static r5_single_tables requirements(r5_single_profile profile)
{
    return profile == R5_SINGLE_59M59S ? hour : stock;
}

void r5_single_bank_requests(r5_single_profile profile,
                             uint32_t bytes[R5_SINGLE_POOL13_REQUESTS])
{
    const r5_single_tables tables = requirements(profile);
    const uint32_t n = tables.common_entries;
    const uint32_t requests[R5_SINGLE_POOL13_REQUESTS] = {
        8u*n, 4u*n, 4u*n, 8u*n, 8u*n, 8u*n, 8u*n,
        345600u, tables.pcm_stsc_bytes, 8u*n, 8u*tables.ctts_rows, n, 3800u
    };
    for (size_t i = 0; i < R5_SINGLE_POOL13_REQUESTS; ++i)
        bytes[i] = requests[i];
}

r5_single_plan r5_single_plan_for(r5_single_profile requested, uint32_t pool13_extra)
{
    r5_single_plan plan = {R5_SINGLE_STOCK, stock, 0u};
    if (!extended(requested))
        return plan;

    uint32_t old[R5_SINGLE_POOL13_REQUESTS], next[R5_SINGLE_POOL13_REQUESTS];
    r5_single_bank_requests(R5_SINGLE_STOCK, old);
    r5_single_bank_requests(requested, next);
    uint32_t extra = 0u;
    for (size_t i = 0; i < R5_SINGLE_POOL13_REQUESTS; ++i)
        extra += 2u * (next[i] - old[i]);
    if (extra <= pool13_extra)
        plan = (r5_single_plan){requested, requirements(requested), extra};
    return plan;
}

r5_single_profile r5_single_admit(r5_single_profile requested,
                                  const r5_single_grant *grant)
{
    if (!extended(requested) || grant == NULL || !grant->one_exfat_writer ||
        !grant->stereo_pcm16_48000 || grant->mode != R5_REC_FHD_2997_H264_LPCM ||
        grant->moov_bytes < MOOV_BYTES)
        return R5_SINGLE_STOCK;
    const r5_single_tables need = requirements(requested);
    for (size_t i = 0; i < 2u; ++i) {
        const r5_single_tables actual = grant->banks[i];
        if (actual.common_entries < need.common_entries || actual.ctts_rows < need.ctts_rows ||
            actual.pcm_stsc_bytes < need.pcm_stsc_bytes)
            return R5_SINGLE_STOCK;
    }
    return requested;
}

/* Strict inequality leaves the last slot free for stock end-of-table checks.
 * Subtract only after checking the current position to avoid unsigned wrap. */
static bool has_room(uint32_t used, uint32_t reserve, uint32_t capacity)
{
    return used < capacity && reserve < capacity - used;
}

r5_single_action r5_single_poll(r5_single_profile admitted, uint32_t elapsed_ms,
                                const r5_single_usage *used, const r5_single_usage *reserve)
{
    if (!extended(admitted))
        return R5_SINGLE_STOCK_TIMING;
    const uint32_t limit_ms = admitted == R5_SINGLE_35_MIN ? 2100000u : 3599000u;
    if (elapsed_ms >= limit_ms)
        return R5_SINGLE_STOP_TIME;
    if (used == NULL || reserve == NULL)
        return R5_SINGLE_STOP_NO_OBSERVATION;

    const r5_single_tables capacity = requirements(admitted);
    const uint32_t pcm_rows = (capacity.pcm_stsc_bytes - 4u) / 8u;
    if (!has_room(used->video_samples, reserve->video_samples, capacity.common_entries) ||
        !has_room(used->other_common_entries, reserve->other_common_entries, capacity.common_entries) ||
        !has_room(used->ctts_rows, reserve->ctts_rows, capacity.ctts_rows) ||
        !has_room(used->pcm_stsc_rows, reserve->pcm_stsc_rows, pcm_rows) ||
        !has_room(used->moov_bytes, reserve->moov_bytes, MOOV_BYTES))
        return R5_SINGLE_STOP_CAPACITY;
    return R5_SINGLE_CONTINUE;
}
