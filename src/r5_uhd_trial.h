#ifndef R5_UHD_TRIAL_H
#define R5_UHD_TRIAL_H

#include "r5_crm_trial.h"
#include "r5_single_file.h"

/* Application policy for a single UHD/DCI MP4 or DCI CRM trial. The caller
 * owns the clock, both writer banks and all measured inputs. Native/manual
 * stop events always win. A CONTINUE decision extends only the elapsed-time
 * limit; STOP actions request normal finalization for this take ID. */
typedef enum {
    R5_UHD_OTHER = 0,
    R5_UHD_AVC,
    R5_UHD_HEVC,
    R5_UHD_CRAW,
#ifdef R5_UHD_LONG
    /* Keep a distinct identity throughout the two writer banks and take. */
    R5_DCI_HEVC,
    R5_DCI_AVC,
    R5_CF_FHD_AVC,
#endif
} r5_uhd_codec;

typedef struct {
    r5_single_tables grant;
    /* Current writer counts; ctts_rows is the occupied row count. */
    uint32_t frames, video_chunks, sync_samples, dependencies, ctts_rows;
    uint32_t pcm_chunks, timecode_chunks, pcm_stsc_rows;
} r5_uhd_index_bank;

typedef struct {
    uint64_t take_id, volume_id; /* nonzero identities for this take and target card */
    /* The pair of file/index objects stays with the caller. Never use an
     * identifier as a pointer or infer file identity from the clock. */
    uint64_t file_id, media_bytes;
    uint32_t pcm_samples_per_channel;
    uint32_t width, height, rate_num, rate_den, cluster_bytes;
    r5_uhd_codec codec;
    bool standard_ipb_sdr_8bit, stereo_pcm16_48000, single_cfexpress_exfat;
    bool standard_crm; /* Canon RAW standard, as distinct from RAW Light */
    bool both_banks_verified; /* independently bounded, nonoverlapping actual grants and usage */
    bool current_writer_callback; /* same live REC and file, with matching native counters */
    bool native_recording_ok; /* all original stop conditions retain priority */
    r5_uhd_index_bank banks[2];
    uint32_t active_bank; /* MP4 bank to which this file's current callback belongs */
    uint32_t header_workspace_bytes; /* smaller of composer/finalizer usable areas */
    /* Normal high-bandwidth mux service. Count only distinct buffer
     * descriptors that belong to this live writer allocation. */
    uint32_t mux_blocks, registered_mux_blocks, bytes_per_mux_block;
    r5_crm_trial_grant crm; /* Only used for DCI 8K CRAW. */
} r5_uhd_observation;

typedef struct {
    uint64_t take_id, volume_id;
    uint64_t file_id, last_media_bytes;
    uint32_t active_bank, last_poll_ms, last_video_frames, last_pcm_samples;
    r5_uhd_codec codec;
    r5_single_action action;
#ifdef R5_UHD_LONG
    uint32_t rate_num, rate_den;
    bool standard_crm;
#endif
} r5_uhd_trial;

#ifdef R5_UHD_LONG
#define UHD_INDEX_ROWS 224000u
#define UHD_SOUND_CHUNKS 22875u
#define UHD_HEADER_BYTES (8u << 20)
/* Native media clocks, distinct from the rounded menu rate. */
uint32_t r5_cf_rate(uint32_t num, uint32_t den);
r5_uhd_codec r5_cf_mp4(uint32_t width, uint32_t height, uint32_t fps_x100);
bool r5_cf_block(r5_uhd_codec codec, uint32_t bytes);
static inline uint32_t r5_uhd_deadline(const r5_uhd_observation *s)
{
    return s->codec == R5_UHD_CRAW || s->rate_num >= 50000u ? 3600000u : 7200000u;
}
#endif

/* Call once during a supported take before the normal time limit. A zero
 * take_id stays stock for the lifetime of this object. A candidate also
 * returns STOCK_TIMING until the original deadline is reached. */
r5_uhd_trial r5_uhd_trial_begin(uint64_t take_id, uint32_t elapsed_ms,
                                const r5_uhd_observation *observation);
r5_single_action r5_uhd_trial_poll(r5_uhd_trial *trial, uint32_t elapsed_ms,
                                   const r5_uhd_observation *observation);
/* A write completion and a GUI timer event need not coincide. Keep the
 * deadline on the GUI clock and compare counters at their observation time.
 * The producer must bound their age and maintain the take identity. */
r5_single_action r5_uhd_trial_poll_at(r5_uhd_trial *trial, uint32_t elapsed_ms,
                                     uint32_t observed_ms, const r5_uhd_observation *observation);

#endif
