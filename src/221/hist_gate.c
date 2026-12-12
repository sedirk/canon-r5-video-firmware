/* SPDX-License-Identifier: GPL-2.0-or-later
 * EOS R5 2.2.1. Never write a Canon-owned variable. One GUI state writer,
 * one property producer. Epoch tags prevent a late event authorizing a new take.
 */
#include <stdint.h>
#include <stdatomic.h>
#include "rec_state.h"
#include "movie_mode.h"
#ifdef R5_LONG_90_MIN
void long90_rec_state(uint32_t old, uint32_t next, uint32_t lr);
#endif
#define READ(a) (*(const volatile uint32_t *)(uintptr_t)(a))
#define TIMER_US (~READ(0xc021000cu))
#define LV_HIST 0x2223cu
#define CACHE_Y 0x22928u
#define CACHE_RGB 0x22938u
#ifdef KEEP_LEVEL
void level_observe(uint32_t old, uint32_t next, uint32_t lr);
#endif
#define MAX_AGE_US 250000u
_Static_assert(ATOMIC_INT_LOCK_FREE == 2, "no runtime lock in a Canon callback");

static uint32_t sequence, armed_id, armed_window;
static _Atomic uint32_t active, window, last_id, fresh_id, last_time;
#ifdef HIST_DIAG
/* All diagnostic facts are private. Tag callbacks with the original take ID.
 * An observation from one take must not qualify another take for display. */
static _Atomic uint32_t pending_window, failure_ms, deadline_ms;
static _Atomic uint32_t received, paired, at_gate, allowed, at_counter, substituted;
#define INFO_HIST 0x22a0cu
#define HIST_COUNT 0x222a8u
#define TRACE(field,value) atomic_store(&(field), (value))
#elif defined(HIST2)
/* hist_live retains the two eligibility checks without diagnostic state. */
static _Atomic uint32_t pending_window, allowed;
#define TRACE(field,value) ((void)0)
#endif

/* Called from the upstream register-preserving GUI_SetRecordingState shim,
 * before the stock setter. Caller identities and old->new matter. */
void rec_state_observe(const uint32_t *saved)
{
    const uint32_t old = READ(REC_STATE_WORD), next = saved[0], lr = saved[5];
#ifdef R5_LONG_90_MIN
    long90_rec_state(old, next, lr);
#endif
#ifdef KEEP_LEVEL
    level_observe(old, next, lr);
#endif
#ifdef HIST2
    if (next == 0 || (old == 0 && next == 1)) {
        TRACE(deadline_ms, 0);
        TRACE(failure_ms, 12000);
        atomic_store(&pending_window, 0);
    }
#endif
    if (old == 0 && next == 1 && lr == REC_PRESS_CALLER) {
        atomic_store(&active, 0);
        const uint32_t y = READ(CACHE_Y), rgb = READ(CACHE_RGB);
        armed_id = (y == 1 && !rgb) ? 0x6d : (rgb == 1 && !y) ? 0x6e : 0;
        armed_window = READ(LV_HIST);
#ifdef HIST2
        if (armed_id && armed_window && !(armed_window & 1))
            atomic_store(&pending_window, armed_window);
#endif
    } else if (old == 2 && next == 3 && lr == REC_CONFIRMED_CALLER) {
#ifdef HIST_DIAG
        atomic_store(&failure_ms, armed_id ? 16000 : 14000);
#endif
        if (armed_id && armed_window && !(armed_window & 1) && READ(LV_HIST) == armed_window
            && sequence < 0x00ffffffu) {
            atomic_store(&window, armed_window);
            atomic_store(&active, (++sequence << 8) | armed_id);
        } else {
            atomic_store(&active, 0);
        }
        armed_id = 0;
    } else if (!(old == 1 && next == 2) && !(old == next && (old == 1 || old == 2 || old == 3))) {
        atomic_store(&active, 0);
        armed_id = 0;
#ifdef HIST2
        atomic_store(&pending_window, 0);
        TRACE(failure_ms, 12000);
#endif
    }
}

/* PROP 0x8005000F dispatch. Mark the second consecutive descriptor notification,
 * not an arbitrary refresh. Never follow a descriptor or a buffer pointer. */
void hist_notify(uint32_t source)
{
    const uint32_t id = atomic_load(&active);
    if (!id || !source || READ(REC_STATE_WORD) != 3) {
        atomic_store(&fresh_id, 0);
        atomic_store(&last_id, 0);
        return;
    }
    const uint32_t now = TIMER_US;
    const int recent = atomic_load(&last_id) == id && now - atomic_load(&last_time) <= MAX_AGE_US;
    atomic_store(&last_time, now);
    atomic_store(&last_id, id);
    atomic_store(&fresh_id, recent ? id : 0);
#ifdef HIST_DIAG
    atomic_store(&received, id);
    if (recent)
        atomic_store(&paired, id);
#endif
}

/* Preserve the stock predicate's result unless every local condition passes.
 * No bypass of the rest of the LiveView component selection or image mute. */
uint32_t hist_decide(uint32_t original, uint32_t item)
{
    const uint32_t id = atomic_load(&active);
#ifdef HIST2
    if (original != 1 || !id || (id & 255) != item)
        return original;
    TRACE(at_gate, id);
    if (READ(0x21eb4u) > 1 || atomic_load(&fresh_id) != id ||
        READ(REC_STATE_WORD) != 3 || READ(LV_HIST) != atomic_load(&window))
#else
    if (original != 1 || !id || (id & 255) != item ||
        atomic_load(&fresh_id) != id || READ(REC_STATE_WORD) != 3 ||
        READ(LV_HIST) != atomic_load(&window) || READ(0x21eb4u) != 0)
#endif
        return original;
    if (TIMER_US - atomic_load(&last_time) > MAX_AGE_US) {
        atomic_store(&fresh_id, 0);
        return original;
    }
#ifdef HIST2
    if (!video_mode_supported() || atomic_load(&active) != id)
        return original;
    atomic_store(&allowed, id);
    return 0;
#else
    return video_mode_supported() && atomic_load(&active) == id ? 0 : original;
#endif
}

#ifdef HIST2
/* Canon recomputes availability before the first new descriptor, often in
 * state 2. Keep bit 8 eligible here, still require the user's INFO bit,
 * matching type, unmuted image and fresh data in the actual drawing path. */
uint32_t hist_layout_decide(uint32_t original)
{
    const uint32_t state = READ(REC_STATE_WORD);
    const uint32_t w = atomic_load(&pending_window);
    if (original != 1 || !w || READ(LV_HIST) != w ||
        !(state == 2 || (state == 3 && atomic_load(&active))) || !video_mode_supported())
        return original;
    return 0;
}

/* E05FF79C is reached only after Canon's component and image-mute checks.
 * Never write the shared transition flag, count or any descriptor ourselves. */
uint32_t hist_counter_decide(uint32_t original)
{
    const uint32_t id = atomic_load(&active);
    if (!id || READ(REC_STATE_WORD) != 3 || atomic_load(&allowed) != id)
        return original;
    TRACE(at_counter, id);
    if (original != 1 || atomic_load(&fresh_id) != id ||
        READ(LV_HIST) != atomic_load(&window) ||
        TIMER_US - atomic_load(&last_time) > MAX_AGE_US ||
        !video_mode_supported() || atomic_load(&active) != id)
        return original;
    TRACE(substituted, id);
    return 0;
}
#endif

#ifdef HIST_DIAG
/* The deadline encodes a single observation at ~6 s. No extra FIO/UI calls.
 * These times report conditions, not a proof of what reached the LCD. */
static uint32_t observation_ms(void)
{
    const uint32_t id = atomic_load(&active);
    if (!id) {
        const uint32_t reason = atomic_load(&failure_ms);
        return reason ? reason : 12000;
    }
    if (READ(LV_HIST) != atomic_load(&window)) return 16000;
    if (atomic_load(&received) != id) return READ(INFO_HIST) == 1 ? 18000 : 20000;
    if (atomic_load(&paired) != id) return 22000;
    if (atomic_load(&at_gate) != id) return 24000;
    if (atomic_load(&allowed) != id) return 26000;
    if (atomic_load(&at_counter) != id) return 28000;
    if (!READ(HIST_COUNT)) return 30000;
    if (READ((id & 255) == 0x6d ? CACHE_Y : CACHE_RGB) != 1) return 32000;
    return atomic_load(&substituted) == id ? 36000 : 34000;
}

uint32_t probe_duration(uint32_t limit, uint32_t elapsed)
{
    if (limit != 1799000u || elapsed < 6000u || elapsed >= limit ||
        READ(REC_STATE_WORD) != 3 || !video_mode_supported())
        return limit;
    uint32_t target = atomic_load(&deadline_ms);
    if (!target && elapsed < 10000u) {
        target = observation_ms();
        atomic_store(&deadline_ms, target);
    }
    return target && elapsed >= target ? elapsed : limit;
}
#endif
