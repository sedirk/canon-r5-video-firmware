/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef R5_CRX_SNAPSHOT_H
#define R5_CRX_SNAPSHOT_H

#include "../r5_uhd_trial.h"

/* Read the current 2.2.1 CRX primary writer during its own file callback.
 * The caller checks REC ownership, controller quality 0 (standard RAW),
 * writer type 2, primary stream, and the single recording destination.
 * Only consume the output on success. No pointer is retained for later use. */
bool r5_crx_snapshot(uintptr_t priv, r5_uhd_observation *out);
bool r5_crx_same_file(uintptr_t priv, const r5_uhd_observation *prior);

#endif
