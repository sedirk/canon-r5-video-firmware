#ifndef R5_CRM_TRIAL_H
#define R5_CRM_TRIAL_H

#include <stdbool.h>
#include <stdint.h>

/* Effective allocations on the current standard RAW writer. Tracks are in
 * video, PCM, timecode, CTMD order. A missing allocation has capacity zero. */
typedef struct {
    uint32_t registered_data_blocks;
    uint32_t smallest_data_block_bytes;
    uint32_t work_bytes;
    uint32_t video_size_entries, video_frames;
    uint32_t samples_per_full_chunk[4];
    uint32_t offset_entries[4], occupied_chunks[4];
} r5_crm_trial_grant;

bool r5_crm_trial_room(const r5_crm_trial_grant *grant);

#endif
