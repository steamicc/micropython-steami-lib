// SPDX-License-Identifier: GPL-3.0-or-later
//
// Sound level of the STeaMi IMP34DT05 module: sum of the squares and
// peak of the PCM samples over a window, as the Arduino driver computes
// them (arduino-steami-lib, SteamiIMP34DT05::publish() and level()).
//
// The interrupt only adds integers: at the end of each window it
// publishes the raw 64-bit sum, the sample count and the peak, with a
// sequence number, and the volume its samples were filtered at. The float
// conversion is done by im34dt05_level_read(),
// outside the interrupt ((float) of a uint64_t calls a libgcc function
// that lives in flash). Pure C, builds on the host.

#ifndef IM34DT05_LEVEL_H
#define IM34DT05_LEVEL_H

#include <stddef.h>
#include <stdint.h>

// Window length in samples (1 ms to 4 000 ms at 16 kHz).
#define IM34DT05_LEVEL_WINDOW_MIN 16
#define IM34DT05_LEVEL_WINDOW_MAX 64000
#define IM34DT05_LEVEL_WINDOW_DEFAULT 1600

typedef struct im34dt05_level {
    // Window in progress.
    uint64_t acc_squares;
    uint32_t acc_count;
    uint16_t acc_peak;
    // Volume (0..6) of the samples of the window in progress.
    uint8_t acc_volume;
    // Window length in samples.
    uint32_t window;
    // Last completed window: sum of the squares, sample count, peak, the
    // volume of its samples, and its sequence number (0 before the first
    // window). The dB SPL of a window is computed with its own volume, so a
    // volume change never rescales a window measured before it.
    uint64_t sum;
    uint32_t count;
    uint16_t peak;
    uint8_t volume;
    uint32_t seq;
} im34dt05_level_t;

// Clear everything, sequence number included (as at a start), and set
// the default window and volume 0 (the stream sets its own volume next).
void im34dt05_level_init(im34dt05_level_t* l);

// Set the volume of the next samples. A new volume drops the window in
// progress, so that no window mixes two gains; the last completed window,
// its volume and `seq` are kept. The same volume changes nothing.
void im34dt05_level_set_volume(im34dt05_level_t* l, uint8_t volume);

// Set the window length (clamped to 16..64 000 samples) and drop the
// window in progress. The last completed window and `seq` are kept, so
// the next window published has exactly the new length.
void im34dt05_level_set_window(im34dt05_level_t* l, uint32_t samples);

// Add `n` samples; publish each window that completes.
void im34dt05_isr_level_add(im34dt05_level_t* l, const int16_t* pcm, size_t n);

// Drop the window in progress (after a discontinuity of the stream).
void im34dt05_isr_level_abandon(im34dt05_level_t* l);

// Return the sequence number of the last completed window, 0 before the
// first one. When it is not 0, set *mean_square to (float)sum / (float)count
// (the Arduino expression) and *peak to its peak (0 to 32768); the volume
// of that window is `volume`. Call it
// outside the interrupt, on a copy taken atomically if the stream runs.
uint32_t im34dt05_level_read(const im34dt05_level_t* l, float* mean_square, uint16_t* peak);

#endif  // IM34DT05_LEVEL_H
