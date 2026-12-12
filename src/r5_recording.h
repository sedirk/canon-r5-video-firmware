#ifndef R5_RECORDING_H
#define R5_RECORDING_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    R5_REC_MODE_UNKNOWN = 0,
    R5_REC_FHD_5994_H264_AAC,
    R5_REC_FHD_2997_H264_LPCM,
    R5_REC_FHD_2997_H264_AAC
} r5_rec_mode;

typedef enum {
    R5_REC_EVENT_NONE = 0,
    R5_REC_EVENT_MANUAL_STOP,
    R5_REC_EVENT_THERMAL_STOP,
    R5_REC_EVENT_CARD_FULL,
    R5_REC_EVENT_LOW_BATTERY,
    R5_REC_EVENT_WRITE_ERROR,
    R5_REC_EVENT_NATIVE_STOPPED
} r5_rec_event;

typedef enum {
    R5_REC_IDLE = 0,
    R5_REC_ACTIVE,
    R5_REC_SPLIT_PENDING,
    R5_REC_HALTED
} r5_rec_phase;

typedef enum {
    R5_REC_NO_ACTION = 0,
    R5_REC_REQUEST_SPLIT,
    R5_REC_REQUEST_STOP
} r5_rec_action;

typedef enum {
    R5_REC_REASON_NONE = 0,
    R5_REC_REASON_VIDEO_TABLE,
    R5_REC_REASON_AAC_TABLE,
    R5_REC_REASON_MANUAL_STOP,
    R5_REC_REASON_THERMAL_STOP,
    R5_REC_REASON_CARD_FULL,
    R5_REC_REASON_LOW_BATTERY,
    R5_REC_REASON_WRITE_ERROR,
    R5_REC_REASON_TAKE_TIMEOUT,
    R5_REC_REASON_SPLIT_TIMEOUT,
    R5_REC_REASON_TELEMETRY_TIMEOUT,
    R5_REC_REASON_INVALID_INPUT,
    R5_REC_REASON_CLOCK,
    R5_REC_REASON_SEQUENCE_EXHAUSTED
} r5_rec_reason;

typedef struct {
    uint32_t video_capacity;
    uint32_t aac_capacity;
    uint32_t split_lead_ms;
    uint32_t stop_reserve_ms;
    uint32_t confirmation_timeout_ms;
    uint32_t telemetry_timeout_ms;
    uint32_t take_limit_ms;
} r5_rec_config;

/* A coherent writer observation at observed_ms on the caller's monotonic clock.
 * Epoch 1 is the initial open file. Increment the epoch only after the writer
 * confirms a successful switch and the new file's counters are active.
 * completed_split_id is sticky: zero initially, then the last confirmed ID.
 * LPCM mode requires aac_entries == 0 because no AAC table is being monitored.
 */
typedef struct {
    uint64_t observed_ms;
    uint64_t take_id;
    r5_rec_mode mode;
    uint32_t file_epoch;
    uint32_t completed_split_id;
    uint32_t video_entries;
    uint32_t aac_entries;
} r5_rec_snapshot;

typedef struct {
    r5_rec_action action;
    r5_rec_reason reason;
    uint32_t split_id;
} r5_rec_decision;

/* Caller-owned, initialized by begin. Serialize calls and treat fields as
 * read-only. Inspect phase and last.file_epoch to track accepted transitions.
 */
typedef struct {
    r5_rec_config config;
    r5_rec_snapshot last;
    uint64_t start_ms;
    uint64_t last_step_ms;
    uint64_t request_ms;
    uint32_t video_rate_numerator;
    uint32_t pending_split_id;
    r5_rec_phase phase;
    bool has_aac;
} r5_rec_session;

r5_rec_config r5_rec_default_config(void);

/* Start an independently confirmed take with an empty writer and a new,
 * nonzero take ID. A rejected profile or config leaves the model idle.
 */
bool r5_rec_begin(r5_rec_session *session, r5_rec_mode mode,
                  uint64_t take_id, uint64_t start_ms,
                  const r5_rec_config *config);

/* Poll even when no snapshot is available. Signal recorder stop or protection
 * events independently of writer telemetry. STOP is returned at most once.
 */
r5_rec_decision r5_rec_step(r5_rec_session *session, uint64_t now_ms,
                            const r5_rec_snapshot *snapshot, r5_rec_event event);

#endif
