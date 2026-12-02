// SPDX-License-Identifier: BSD-3-Clause
//
// PDM to PCM filter of the STeaMi IMP34DT05 module, ported from the
// Arduino driver (arduino-steami-lib, lib/im34dt05/src/SteamiPdmFilter),
// itself ported from STMicroelectronics' X-NUCLEO-IKS02A1-Audio library:
// see im34dt05_filter.c for the origin, the changes and the licence.
//
// Turns a PDM bit stream (1.28 MHz) into 16-bit PCM samples (16 kHz):
//
//   1. sinc3 filter decimating by 8, computed with lookup tables (one
//      output per PDM byte);
//   2. sinc4 FIR decimating by 10, whose coefficients set the volume;
//   3. first-order high-pass filter removing the DC offset.
//
// Pure C: no MicroPython or HAL header, so the file also builds on the
// host for the tests. The lookup tables and the FIR row are computed at
// run time into RAM (the interrupt path reads nothing in flash).

#ifndef IM34DT05_FILTER_H
#define IM34DT05_FILTER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

// Volume 0 mutes the output; volume v multiplies the signal by 2 * v.
#define IM34DT05_VOLUME_MAX 6
#define IM34DT05_VOLUME_DEFAULT 5

// PDM bytes per PCM sample (decimation 8 * 10, 8 bits per byte).
#define IM34DT05_PDM_BYTES_PER_SAMPLE 10
// PDM bytes of one slot per 1 ms block (16 samples).
#define IM34DT05_PDM_BYTES_PER_BLOCK 160

// FIR decimator: 37 taps (sinc4, decimation 10), padded to 38 with a
// zero tap in front so that the dot product runs over whole pairs.
#define IM34DT05_FIR_TAPS 37
#define IM34DT05_FIR_DECIMATION 10
#define IM34DT05_FIR_WINDOW (IM34DT05_FIR_TAPS + 1)
// sinc3 outputs kept between calls: the next FIR window minus the
// samples still to come (FIR_KEEP plus the phase).
#define IM34DT05_FIR_KEEP (IM34DT05_FIR_WINDOW - IM34DT05_FIR_DECIMATION)
#define IM34DT05_FIR_HISTORY_MAX (IM34DT05_FIR_KEEP + IM34DT05_FIR_DECIMATION - 1)
// Samples of the work array of im34dt05_isr_filter_process(): the kept
// sinc3 outputs, then up to one block of new ones (394 bytes).
#define IM34DT05_FILTER_WORK (IM34DT05_FIR_HISTORY_MAX + IM34DT05_PDM_BYTES_PER_BLOCK)

// Lookup tables of the sinc3 stage, shared by every filter (1 536 B).
// packed: for each byte value, its sinc3 terms as the newest byte (low
// half-word) and as the previous byte (high half-word). oldest: its terms
// as the oldest byte (6 low bits), indexed by the whole byte.
typedef struct im34dt05_tables {
    int32_t packed[256];
    int16_t oldest[256];
} im34dt05_tables_t;

typedef struct im34dt05_filter {
    const im34dt05_tables_t* tables;
    // FIR row of the current volume, oldest sample first (76 B).
    int16_t fir[IM34DT05_FIR_WINDOW] __attribute__((aligned(4)));
    // The FIR_KEEP + fir_phase newest sinc3 outputs, oldest first.
    int16_t history[IM34DT05_FIR_HISTORY_MAX] __attribute__((aligned(4)));
    // Last two PDM bytes: newest in bits 16..23, previous in bits 8..15.
    uint32_t cic_window;
    // High-pass filter state: previous input and previous output.
    int32_t hp_prev_in;
    int16_t hp_prev_out;
    // sinc3 outputs since the last FIR output (0 to 9).
    uint8_t fir_phase;
    uint8_t volume;
} im34dt05_filter_t;

// Compute the sinc3 lookup tables (once, before any filter uses them).
void im34dt05_tables_init(im34dt05_tables_t* t);

// Clear the state of `f`, point it at `t` and set its volume (0..6;
// a value above 6 gives the default volume).
void im34dt05_filter_init(im34dt05_filter_t* f, const im34dt05_tables_t* t, uint8_t volume);

// Set the volume and recompute the FIR row. Returns false, and keeps the
// current volume, above IM34DT05_VOLUME_MAX.
bool im34dt05_filter_set_volume(im34dt05_filter_t* f, uint8_t volume);

// Clear the filter state, as after init. Keeps the volume.
void im34dt05_isr_filter_reset(im34dt05_filter_t* f);

// Filter `count` PDM bytes read every `stride` bytes from `pdm` (stride 2
// picks one slot of the SAI frames). Each byte holds 8 PDM bits, the
// oldest one in the MSB. Writes one PCM sample per 10 bytes to `pcm`
// (room for count / 10 + 1 samples) and returns the number written; the
// remainder is kept for the next call. `work` holds IM34DT05_FILTER_WORK
// samples, 4-byte aligned, and keeps nothing between calls: one array can
// serve every filter that is not run at the same time (the module keeps it
// in its stream, off the stack of the DMA interrupt).
size_t im34dt05_isr_filter_process(im34dt05_filter_t* f, const uint8_t* pdm, size_t count,
                                   size_t stride, int16_t* pcm, int16_t* work);

#endif  // IM34DT05_FILTER_H
