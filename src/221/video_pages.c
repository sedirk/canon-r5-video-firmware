/* SPDX-License-Identifier: GPL-3.0-or-later
 * Derived from r-mod feature_pages.c.
 * The first page contains only the upstream two-core synchronization hook.
 */
#include "root_plan.h"
#include "feature_pages.h"
#include "code_patch.h"

extern char _resident_start[], _resident_data_end[];
extern uint32_t boot_shadow_page[];
extern void root_peer_shim(void), rec_state_entry(void), hist_gate_entry(void), hist_notify_entry(void);
extern void split_entry(void), split_flag_entry(void), stop_entry(void);
extern void hist_layout_entry(void), hist_counter_entry(void);
extern void level_layout_entry(void);
extern void play25_duration_entry(void);
extern void capacity_fractional_duration_entry(void);
extern void long90_init_entry(void), long90_sample_entry(void);
extern void uhd_header_request(void), uhd_header_fill(void), uhd_header_write(void);
#if FEATURE_PAGE_COUNT > 1
uint32_t other_pages[FEATURE_PAGE_COUNT - 1][1024] __attribute__((aligned(4096)));
#endif
volatile uint32_t feature_reference_checksums[FEATURE_PAGE_COUNT];
#include "video_targets.h"
static unsigned prepared;

unsigned feature_prepare_pages(void)
{
    prepared = 0;
    for (unsigned n = 0; n < FEATURE_WITNESS_COUNT; ++n) {
        const struct feature_witness *w = &feature_witnesses[n];
        if (root_page_checksum((const volatile uint32_t *)(uintptr_t)w->va) != w->checksum)
            return 1;
    }
    for (unsigned n = 0; n < FEATURE_PAGE_COUNT; ++n) {
        const volatile uint32_t *rom = (const volatile uint32_t *)(uintptr_t)feature_targets[n].va;
        uint32_t *copy = (uint32_t *)(uintptr_t)feature_targets[n].pa;
        for (unsigned i = 0; i < 1024; ++i)
            copy[i] = rom[i];
        if (root_page_checksum(copy) != expected_pages[n])
            return 2;
        if (code_patch_apply((uint8_t *)copy, feature_targets[n].va, hooks,
                             sizeof(hooks)/sizeof(*hooks), (uintptr_t)_resident_start,
                             (uintptr_t)_resident_data_end))
            return 3;
#ifdef PLAY35_PAGE
        /* Keep Canon's comparison and change only its 29.97p duration. */
        if (feature_targets[n].va == PLAY35_PAGE) {
            if (copy[PLAY35_WORD_INDEX] != PLAY35_STOCK_WORD)
                return 4;
            copy[PLAY35_WORD_INDEX] = PLAY35_LIMIT_WORD;
        }
#endif
        feature_reference_checksums[n] = root_page_checksum(copy);
    }
    prepared = 1;
    return 0;
}

int feature_pages_match(unsigned virtual_view)
{
    if (!prepared) return 0;
    for (unsigned n = 0; n < FEATURE_PAGE_COUNT; ++n) {
        uint32_t address = virtual_view ? feature_targets[n].va : feature_targets[n].pa;
        if (root_page_checksum((const volatile uint32_t *)(uintptr_t)address)
                != feature_reference_checksums[n])
            return 0;
    }
    return 1;
}
