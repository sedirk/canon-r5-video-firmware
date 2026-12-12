/* SPDX-License-Identifier: GPL-2.0-or-later */
#ifndef R5_MOVIE_MODE_H
#define R5_MOVIE_MODE_H
#include <stdint.h>

/* Read only the Movie bank of the stock E07D8644 selector. Do not call GUI
 * services inside a writer callback. Conservative initial MP4 subset only. */
static inline uint32_t video_word(uintptr_t base, uint32_t field)
{
    return *(const volatile uint32_t *)(base + field);
}
static inline int video_mode_supported(void)
{
    uintptr_t gui = video_word(0x171dcu,0);
    if (!gui || (gui & 3u) || gui > 0xffffe000u ||
        (video_word(gui,0x1f8) != 0x14 && video_word(gui,0x214) != 1) ||
        video_word(0x9050,0) == 1 || video_word(gui,0x90) != 0 ||
        video_word(gui,0xf9c) != 0 ||
        *(const volatile uint8_t *)(gui+0x1dfc) != 0)
        return 0;
    const uintptr_t p = gui+0xf10;
    const uint32_t fps = video_word(p,8);
    return video_word(p,4)==0 && (fps==2997 || fps==5994 || fps==2500 || fps==5000)
        && video_word(p,0x14)==3 && video_word(p,0x18)==1 && video_word(p,0x1c)==0 &&
        video_word(0x171dcu,0)==gui;
}
#endif
