/* SPDX-License-Identifier: GPL-3.0-or-later
 * EOS R5 2.2.1. Only retain a level eligible for drawing and subscribed before
 * the press. The INFO writer and the dialog still use Canon's own checks.
 */
#include "rec_state.h"
#include "movie_mode.h"

#define READ(a) (*(const volatile uint32_t *)(uintptr_t)(a))
#define LEVEL_DIALOG 0x22e28u
#define LEVEL_VISIBLE 0x22e3cu
#define LEVEL_REQUESTED 0x22a20u
#define MOVIE_START_CALLER 0xe0b0bf2bu
static _Atomic uint32_t level_window;

/* Called from the existing pre-setter observer. Independent of which
 * histogram (if any) is selected. No writes to the dialog or LIS property. */
void level_observe(uint32_t old, uint32_t next, uint32_t lr)
{
    if (old == 0 && next == 1 && lr == REC_PRESS_CALLER) {
        const uint32_t w = READ(LEVEL_DIALOG);
        const int selected = w && !(w & 1u) && READ(LEVEL_VISIBLE) == 1 &&
                             READ(LEVEL_REQUESTED) == 1 && READ(LEVEL_DIALOG) == w;
        atomic_store(&level_window, selected ? w : 0);
        return;
    }
    if ((old == 1 && next == 2 && lr == MOVIE_START_CALLER) ||
        (old == 2 && next == 3 && lr == REC_CONFIRMED_CALLER) ||
        (old == next && old >= 1 && old <= 3))
        return;
    atomic_store(&level_window, 0);
}

uint32_t level_layout_decide(uint32_t original)
{
    const uint32_t w = atomic_load(&level_window);
    const uint32_t state = READ(REC_STATE_WORD);
    if (original != 1 || !w || (state != 2 && state != 3) ||
        READ(LEVEL_DIALOG) != w || !video_mode_supported() ||
        READ(REC_STATE_WORD) != state || atomic_load(&level_window) != w)
        return original;
    return 0;
}
