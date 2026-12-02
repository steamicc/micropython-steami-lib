// SPDX-License-Identifier: GPL-3.0-or-later
//
// Sound level of the STeaMi IMP34DT05 module. Ported from the Arduino
// driver (arduino-steami-lib, lib/im34dt05/src/SteamiIMP34DT05.cpp:
// publish() for the sums, level() for the mean of the squares), with the
// float conversion moved out of the interrupt.

#include "im34dt05_level.h"

#if defined(__GNUC__) && !defined(__clang__)
#define IM34DT05_HOT __attribute__((optimize("O2", "no-tree-loop-distribute-patterns")))
#else
#define IM34DT05_HOT
#endif

void im34dt05_level_init(im34dt05_level_t* l) {
    l->window = IM34DT05_LEVEL_WINDOW_DEFAULT;
    l->acc_volume = 0;
    im34dt05_isr_level_abandon(l);
    l->sum = 0;
    l->count = 0;
    l->peak = 0;
    l->volume = 0;
    l->seq = 0;
}

void im34dt05_level_set_volume(im34dt05_level_t* l, uint8_t volume) {
    if (volume != l->acc_volume) {
        l->acc_volume = volume;
        im34dt05_isr_level_abandon(l);
    }
}

void im34dt05_level_set_window(im34dt05_level_t* l, uint32_t samples) {
    if (samples < IM34DT05_LEVEL_WINDOW_MIN) {
        samples = IM34DT05_LEVEL_WINDOW_MIN;
    } else if (samples > IM34DT05_LEVEL_WINDOW_MAX) {
        samples = IM34DT05_LEVEL_WINDOW_MAX;
    }
    l->window = samples;
    im34dt05_isr_level_abandon(l);
}

void im34dt05_isr_level_abandon(im34dt05_level_t* l) {
    l->acc_squares = 0;
    l->acc_count = 0;
    l->acc_peak = 0;
}

IM34DT05_HOT void im34dt05_isr_level_add(im34dt05_level_t* l, const int16_t* pcm, size_t n) {
    // Local copies, stored once (the loop runs in the interrupt).
    uint64_t squares = l->acc_squares;
    uint32_t count = l->acc_count;
    uint16_t peak = l->acc_peak;
    const uint32_t window = l->window;

    for (size_t i = 0; i < n; i++) {
        int32_t value = pcm[i];
        uint16_t magnitude = (uint16_t)(value < 0 ? -value : value);
        squares += (uint32_t)(value * value);
        if (magnitude > peak) {
            peak = magnitude;
        }
        if (++count >= window) {
            l->sum = squares;
            l->count = count;
            l->peak = peak;
            l->volume = l->acc_volume;
            uint32_t seq = l->seq + 1;
            l->seq = seq != 0 ? seq : 1;  // 0 means "no window yet"
            squares = 0;
            count = 0;
            peak = 0;
        }
    }

    l->acc_squares = squares;
    l->acc_count = count;
    l->acc_peak = peak;
}

uint32_t im34dt05_level_read(const im34dt05_level_t* l, float* mean_square, uint16_t* peak) {
    uint32_t seq = l->seq;
    if (seq != 0) {
        *mean_square = (float)l->sum / (float)l->count;
        *peak = l->peak;
    }
    return seq;
}
