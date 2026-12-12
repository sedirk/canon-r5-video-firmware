/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_MP4_SNAPSHOT_H
#define R5_MP4_SNAPSHOT_H

#include "../r5_uhd_trial.h"

/* Called by the owner of a live 2.2.1 primary MP4 writer. The caller checks
 * the REC, single destination, 8-bit IPB Standard and Log/PQ flags at MVR
 * level. Keep take, volume and event identities in the caller. Never retain
 * writer pointers for later GUI reads. Discard the whole result on failure. */
bool r5_mp4_snapshot(uintptr_t priv, r5_uhd_observation *out);
/* A transient counter mismatch may reuse the last report only while the
 * primary storage, format, file and bank are demonstrably unchanged. */
bool r5_mp4_same_file(uintptr_t priv, const r5_uhd_observation *prior);
#ifdef R5_UHD_LONG
bool uhd_prepare_mp4(uintptr_t priv);
int uhd_accept_sample(uintptr_t param, uintptr_t file, uintptr_t sample);
uint32_t uhd_header_limit(uintptr_t priv);
#endif

#endif
