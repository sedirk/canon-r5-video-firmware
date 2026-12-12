#include "r5_crm_trial.h"

bool r5_crm_trial_room(const r5_crm_trial_grant *g)
{
#ifdef R5_UHD_LONG
    const uint32_t target_frames = 107895u, group = 15u;
    if (!g || g->video_size_entries != 108000u) return false;
    for (unsigned i=0; i<4; ++i)
        if (g->offset_entries[i] != 7200u) return false;
#else
    /* Round 35 minutes at 30000/1001 up to a complete 15-frame group.
     * At this target the verified video size table still has 45,060 entries
     * left. Leave at least one further group for native finalization. */
    const uint32_t target_frames = 62940u, group = 15u;
#endif
    const uint32_t target_chunks = target_frames / group;
    const uint32_t full_chunk[4] = {15u, 24024u, 15u, 15u};
    if (!g || g->registered_data_blocks != 3u || g->smallest_data_block_bytes < (32u << 20) ||
        g->work_bytes < (16u << 20) || g->video_size_entries < target_frames + group ||
        !g->video_frames || g->video_frames > g->video_size_entries - group)
        return false;
    /* The video count and offsets describe the same completed append. Only
     * the other tracks may be partway through an interleaving group. */
    const uint32_t completed = g->video_frames / group;
    if (g->occupied_chunks[0] != completed + (g->video_frames % group != 0))
        return false;
    for (unsigned i = 0; i < 4; ++i) {
        if (g->samples_per_full_chunk[i] != full_chunk[i] ||
            g->occupied_chunks[i] < completed || g->occupied_chunks[i] > completed + 1u ||
            g->offset_entries[i] <= target_chunks || !g->occupied_chunks[i] ||
            g->occupied_chunks[i] >= g->offset_entries[i])
            return false;
    }
    return true;
}
