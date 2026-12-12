/* SPDX-License-Identifier: GPL-2.0-or-later
 * Pure host policy checks. No ROM, cards, emulated service calls or media.
 * Compile this and both trial modules with -DR5_UHD_LONG=1. */
#include "r5_uhd_trial.h"

#include <stdio.h>
#include <stdlib.h>

#ifndef R5_UHD_LONG
#error "Build all translation units with -DR5_UHD_LONG=1"
#endif

#define CHECK(x) do { if (!(x)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #x); exit(EXIT_FAILURE); \
} } while (0)

enum { STOCK = 1799000, HOUR = 3600000 };
typedef struct { uint32_t fps, num, den, group, deadline; } clock_case;
static const clock_case clocks[] = {
    {2398, 24000, 1001, 12, 2*HOUR}, {2400, 24000, 1000, 12, 2*HOUR},
    {2500, 25000, 1000, 12, 2*HOUR}, {2997, 30000, 1001, 15, 2*HOUR},
    {5000, 50000, 1000, 24, HOUR},   {5994, 60000, 1001, 30, HOUR}
};
typedef struct { uint32_t w, h; r5_uhd_codec codec; bool cinema, high_rate; } geometry;
static const geometry sizes[] = {
    {1920,1080,R5_CF_FHD_AVC,false,true}, {3840,2160,R5_UHD_AVC,false,true},
    {4096,2160,R5_DCI_AVC,true,true}, {7680,4320,R5_UHD_HEVC,false,false},
    {8192,4320,R5_DCI_HEVC,true,false}
};

/* Model completed groups only. Synthetic byte counts exercise liveness and
 * RAW size checks, not an encoder, the writer layout or sustained bandwidth. */
static void advance(r5_uhd_observation *s, const clock_case *c, uint32_t ms)
{
    uint32_t frames = (uint32_t)((uint64_t)ms * c->num / (c->den * 1000u));
    const uint32_t groups = frames / c->group;
    frames = groups * c->group;
    s->pcm_samples_per_channel = (uint32_t)((uint64_t)frames * c->den * 48000u / c->num);
    if (s->codec == R5_UHD_CRAW) {
        s->crm.video_frames = frames;
        for (unsigned i = 0; i < 4; ++i) s->crm.occupied_chunks[i] = groups;
        s->media_bytes = (s->standard_crm ? 11000000ull : 7100000ull) * frames;
    } else {
        r5_uhd_index_bank *b = &s->banks[0];
        b->frames = b->video_chunks = b->dependencies = frames;
        b->ctts_rows = (2u * frames + 2u) / 3u;
        b->pcm_chunks = b->timecode_chunks = b->sync_samples = groups;
        b->pcm_stsc_rows = 1;
        s->media_bytes = 500000ull * frames;
    }
}

static void exercise(const geometry *g, const clock_case *c, bool standard_raw)
{
    const bool raw = g->codec == R5_UHD_CRAW;
    const uint32_t target = raw ? HOUR : c->deadline;
    r5_uhd_observation s = {
        .take_id=8, .volume_id=2, .file_id=3, .width=g->w, .height=g->h, .codec=g->codec,
        .rate_num=c->num, .rate_den=c->den, .cluster_bytes=524288,
        .stereo_pcm16_48000=true, .single_cfexpress_exfat=true, .native_recording_ok=true,
        .current_writer_callback=true, .standard_ipb_sdr_8bit=!raw, .standard_crm=standard_raw,
        .both_banks_verified=!raw, .header_workspace_bytes=8u<<20,
        .registered_mux_blocks=3, .mux_blocks=3, .bytes_per_mux_block=32u<<20,
        .crm={.registered_data_blocks=3, .smallest_data_block_bytes=32u<<20,
              .work_bytes=16u<<20, .video_size_entries=108000,
              .samples_per_full_chunk={15,24024,15,15}, .offset_entries={7200,7200,7200,7200}}
    };
    if (g->codec == R5_CF_FHD_AVC)
        s.bytes_per_mux_block = (c->fps >= 5000 ? 43u : 21u) * 524288u;
    for (unsigned i=0; i<2; ++i)
        s.banks[i].grant = (r5_single_tables){224000,224000,32768};
    CHECK(r5_uhd_deadline(&s) == target);
    advance(&s,c,STOCK-1);
    r5_uhd_trial t = r5_uhd_trial_begin(s.take_id,STOCK-1,&s);
    CHECK(t.take_id == s.take_id);
    CHECK(r5_uhd_trial_poll(&t,STOCK-1,&s) == R5_SINGLE_STOCK_TIMING);

    /* A failed first extension must never be admitted by a later good poll. */
#define FALLBACK(change) do { \
    r5_uhd_observation bad = s; r5_uhd_trial copy = t; change; \
    CHECK(r5_uhd_trial_poll(&copy,STOCK,&bad) == R5_SINGLE_STOCK_TIMING); \
    CHECK(r5_uhd_trial_poll(&copy,STOCK+1,&s) == R5_SINGLE_STOCK_TIMING); \
} while (0)
    FALLBACK(bad.cluster_bytes=262144);
    FALLBACK(bad.single_cfexpress_exfat=false);
    FALLBACK(bad.stereo_pcm16_48000=false);
    FALLBACK(bad.current_writer_callback=false);
    FALLBACK(bad.native_recording_ok=false);
    FALLBACK(bad.file_id++);
    FALLBACK(bad.media_bytes--);
    FALLBACK(bad.pcm_samples_per_channel=1);
    if (raw) {
        FALLBACK(bad.standard_crm=!s.standard_crm);
        FALLBACK(bad.crm.offset_entries[3]--);
    } else {
        FALLBACK(bad.standard_ipb_sdr_8bit=false);
        FALLBACK(bad.banks[1].grant.ctts_rows--);
        FALLBACK(bad.header_workspace_bytes--);
        FALLBACK(bad.registered_mux_blocks--);
    }
#undef FALLBACK
    r5_uhd_trial late=t;
    CHECK(r5_uhd_trial_poll(&late,STOCK+2001,&s) == R5_SINGLE_STOCK_TIMING);
    CHECK(r5_uhd_trial_poll(&t,STOCK,&s) == R5_SINGLE_CONTINUE);
    r5_uhd_trial lost=t;
    CHECK(r5_uhd_trial_poll(&lost,STOCK+1,NULL) == R5_SINGLE_STOP_NO_OBSERVATION);
    CHECK(r5_uhd_trial_poll(&lost,STOCK+2,&s) == R5_SINGLE_STOP_NO_OBSERVATION);
    r5_uhd_trial short_grant=t;
    r5_uhd_observation bad=s;
    if (raw) bad.crm.video_size_entries--;
    else bad.banks[0].pcm_chunks=22875u-900u;
    CHECK(r5_uhd_trial_poll(&short_grant,STOCK+1,&bad) == R5_SINGLE_STOP_CAPACITY);

    if (target > HOUR) {
        advance(&s,c,HOUR);
        CHECK(r5_uhd_trial_poll(&t,HOUR,&s) == R5_SINGLE_CONTINUE);
    }
    advance(&s,c,target-1);
    CHECK(r5_uhd_trial_poll(&t,target-1,&s) == R5_SINGLE_CONTINUE);
    CHECK(r5_uhd_trial_poll(&t,target,&s) == R5_SINGLE_STOP_TIME);
    CHECK(r5_uhd_trial_poll(&t,target+1,NULL) == R5_SINGLE_STOP_TIME);
}

int main(void)
{
    unsigned accepted=0, denied=0;
    for (unsigned i=0; i<sizeof(sizes)/sizeof(sizes[0]); ++i) {
        const geometry *g=&sizes[i];
        for (unsigned j=0; j<sizeof(clocks)/sizeof(clocks[0]); ++j) {
            const clock_case *c=&clocks[j];
            CHECK(r5_cf_rate(c->num,c->den)==c->fps);
            bool allowed=(g->cinema || c->fps!=2400) && (g->high_rate || c->fps<5000);
            CHECK(r5_cf_mp4(g->w,g->h,c->fps)==(allowed ? g->codec : R5_UHD_OTHER));
            if (allowed) { exercise(g,c,false); ++accepted; }
            else ++denied;
        }
    }
    CHECK(accepted==23 && denied==7);
    CHECK(r5_cf_mp4(4096,2160,11988)==R5_UHD_OTHER);
    CHECK(r5_cf_mp4(8192,5464,2500)==R5_UHD_OTHER);
    CHECK(r5_cf_rate(24020,1001)==2400 && r5_cf_rate(25030,1001)==2500);
    CHECK(r5_cf_rate(50050,1001)==5000 && r5_cf_rate(30000,0)==0);
    const geometry raw = {8192,4320,R5_UHD_CRAW,true,false};
    exercise(&raw,&clocks[3],true);
    exercise(&raw,&clocks[3],false);
    puts("PASS: 23 MP4 and 2 RAW host policy cases, deadlines, fallback and close checks.");
    return 0;
}
