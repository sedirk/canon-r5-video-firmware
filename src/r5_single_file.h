#ifndef R5_SINGLE_FILE_H
#define R5_SINGLE_FILE_H

#include "r5_recording.h"

/* Single-file MP4 policy for one exFAT writer, FHD AVC 30000/1001,
 * stereo signed 16-bit LPCM at 48000 Hz. All counts refer to one file.
 * The caller owns the writer, its allocations and the recording session. */
typedef enum {
    R5_SINGLE_STOCK = 0,
    R5_SINGLE_35_MIN,
    R5_SINGLE_59M59S
} r5_single_profile;

typedef struct {
    uint32_t common_entries;   /* video and other frame-indexed arrays */
    uint32_t ctts_rows;        /* eight bytes per offset run */
    uint32_t pcm_stsc_bytes;   /* eight bytes per native row + four-byte trailer */
} r5_single_tables;

typedef struct {
    r5_single_profile profile;
    r5_single_tables tables;       /* requested per bank; two banks per writer */
    uint32_t extra_pool13_bytes;   /* combined increase over both stock banks */
} r5_single_plan;

/* pool13_extra is already available after reserving the stock layout.
 * Request sizes are for the normal 2.2.1 writer described in
 * docs/long-recording-generations.md. AAC storage is sized independently. */
r5_single_plan r5_single_plan_for(r5_single_profile requested, uint32_t pool13_extra);

/* Sizes in stock pool-13 request order for one bank. The separate pool-14
 * request stays at 249600 bytes per bank. */
#define R5_SINGLE_POOL13_REQUESTS 13u
void r5_single_bank_requests(r5_single_profile profile,
                             uint32_t bytes[R5_SINGLE_POOL13_REQUESTS]);

typedef struct {
    r5_single_tables banks[2];     /* effective capacities including count checks */
    uint32_t moov_bytes;          /* smallest verified composer/finalizer limit */
    bool stereo_pcm16_48000;
    bool one_exfat_writer;
    r5_rec_mode mode;
} r5_single_grant;

/* The caller only reports effective granted storage after all requests succeed
 * and initialization completes. Partial grants leave the stock policy active. */
r5_single_profile r5_single_admit(r5_single_profile requested,
                                  const r5_single_grant *grant);

typedef struct {
    uint32_t video_samples;
    uint32_t other_common_entries; /* maximum across the other frame-indexed arrays */
    uint32_t ctts_rows;            /* number of occupied rows, not last row index */
    uint32_t pcm_stsc_rows;
    uint32_t moov_bytes;           /* bytes including other tracks and header overhead */
} r5_single_usage;

typedef enum {
    R5_SINGLE_STOCK_TIMING = 0,
    R5_SINGLE_CONTINUE,
    R5_SINGLE_STOP_TIME,
    R5_SINGLE_STOP_CAPACITY,
    R5_SINGLE_STOP_NO_OBSERVATION
} r5_single_action;

/* Only poll an admitted take. A usable measurement is bound to the same file,
 * bank and capture mode. Supply NULL if it becomes stale or the binding changes.
 * reserve bounds all growth through the next poll and completion of normal
 * close, including queued samples. A field can be zero if no growth is due.
 * The caller must enforce the returned stop and all independent native stops. */
r5_single_action r5_single_poll(r5_single_profile admitted, uint32_t elapsed_ms,
                                const r5_single_usage *used, const r5_single_usage *reserve);

#endif
