// SPDX-License-Identifier: BSD-3-Clause
//
// PDM to PCM filter of the STeaMi IMP34DT05 module.
//
// Ported from the Arduino driver of the STeaMi (arduino-steami-lib,
// lib/im34dt05/src/SteamiPdmFilter.cpp, lines 83-422), itself ported
// from STMicroelectronics' X-NUCLEO-IKS02A1-Audio library, version 1.1.1
// (https://github.com/stm32duino/X-NUCLEO-IKS02A1-Audio):
// LuT_Filter_SINC3_4_DEC_8.cpp (sinc3 lookup tables), pdm2pcm.cpp (FIR
// decimator and its per-volume coefficients) and iir_hp.cpp (high-pass
// filter).
//
// Changes of the Arduino port (STeaMi contributors, same licence): one
// state structure instead of global variables; only the sinc3, "byte
// left MSB", sequential-byte path; FIR with exact 64-bit sums (SMLALD on
// a Cortex-M4) over taps padded to 38; one block at a time; LuT1 and LuT2
// packed into one table of 32-bit words and LuT3 indexed by the whole
// byte; high-pass filter in 32 bits; saturation instead of wrap-around;
// no 4-sample output delay; input read with a stride.
//
// Changes of this C port (STeaMi contributors, same licence):
// - C instead of C++, for a MicroPython user module;
// - the tables are computed at run time into a structure the caller
//   allocates (RAM), instead of being stored: ST's sinc3 tables are
//   64 * sum(SINC3[off + t] * (bit t ? +1 : -1)), and ST's FIR row v is
//   (b_k * v * 65536 + 5000) / 10000 with b the sinc4 (1 + ... + z^9)^4,
//   sum 10 000. The host tests compare them with ST's values, all equal;
// - each filter holds the FIR row of its volume (76 bytes);
// - the functions of the interrupt path call no library function
//   (memcpy, memmove) and read no const data; only the sinc3 and FIR
//   loops are compiled with -O2.
// The output is bit-identical to the Arduino driver: the host tests
// replay its golden vectors.
//
// Original licence (LICENSE.md of the X-NUCLEO-IKS02A1-Audio library):
//
// COPYRIGHT(c) 2021 STMicroelectronics
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are
// met:
//
// Redistributions of source code must retain the above copyright notice,
// this list of conditions and the following disclaimer.
// Redistributions in binary form must reproduce the above copyright
// notice, this list of conditions and the following disclaimer in the
// documentation and/or other materials provided with the distribution.
// Neither the name of STMicroelectronics nor the names of its contributors
// may be used to endorse or promote products derived from this software
// without specific prior written permission.
// THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS
// IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED
// TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A
// PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
// HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
// SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED
// TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
// PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
// LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
// NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
// SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

#include "im34dt05_filter.h"

// The DSP extension of the Cortex-M4 (STM32WB55): SMLALD and SSAT.
// Elsewhere (host tests) portable code computes the same values.
#if defined(__ARM_FEATURE_SIMD32) && defined(__ARM_FEATURE_SAT)
#include <arm_acle.h>
#define IM34DT05_FILTER_ACLE 1
#endif

// The port builds for size (-Os): only the hot loops are optimised for
// speed, and they keep -fno-tree-loop-distribute-patterns (no memcpy or
// memset call inserted in the interrupt path).
#if defined(__GNUC__) && !defined(__clang__)
#define IM34DT05_HOT __attribute__((optimize("O2", "no-tree-loop-distribute-patterns")))
#else
#define IM34DT05_HOT
#endif
#define IM34DT05_INLINE static inline __attribute__((always_inline))

// sinc3 filter, decimation 8: (1 + z + ... + z^7)^3, 22 taps, sum 512.
// Scaled by 64, a full-scale PDM stream gives +/-32768. Read by
// im34dt05_tables_init() only.
static const uint8_t SINC3[22] = {1,  3,  6,  10, 15, 21, 28, 36, 42, 46, 48,
                                  48, 46, 42, 36, 28, 21, 15, 10, 6,  3,  1};

// First half of the sinc4 FIR, decimation 10: (1 + z + ... + z^9)^4, 37
// symmetric taps (the 19th is the centre), sum 10 000. Row v of ST's
// fir_taps has a DC gain of 2 * v in Q15: (b * v * 65536 + 5000) / 10000.
// Read by im34dt05_filter_set_volume() only.
static const uint16_t SINC4_HALF[19] = {1,   4,   10,  20,  35,  56,  84,  120, 165, 220,
                                        282, 348, 415, 480, 540, 592, 633, 660, 670};

#define IM34DT05_SINC4_SUM 10000u
#define IM34DT05_HP_FEEDBACK 32113  // round(0.98 * 2^15): pole of the high-pass filter

// --- Tables and volume (outside the interrupt) -----------------------------

void im34dt05_tables_init(im34dt05_tables_t* t) {
    // For each byte value, the sinc3 terms of its bits (+1 for a 1, -1 for
    // a 0), bit 0 being the newest: taps 0..7 when the byte is the newest
    // (ST's LuT1), 8..15 as the previous byte (LuT2), 16..21 for its 6 low
    // bits as the oldest byte (LuT3).
    for (int value = 0; value < 256; value++) {
        int32_t newest = 0;
        int32_t previous = 0;
        int32_t oldest = 0;
        for (int bit = 0; bit < 8; bit++) {
            int32_t sign = ((value >> bit) & 1) ? 1 : -1;
            newest += sign * SINC3[bit];
            previous += sign * SINC3[8 + bit];
            if (bit < 6) {
                oldest += sign * SINC3[16 + bit];
            }
        }
        uint32_t low = (uint16_t)(newest * 64);
        uint32_t high = (uint16_t)(previous * 64);
        t->packed[value] = (int32_t)((high << 16) | low);
        t->oldest[value] = (int16_t)(oldest * 64);
    }
}

void im34dt05_filter_init(im34dt05_filter_t* f, const im34dt05_tables_t* t, uint8_t volume) {
    f->tables = t;
    if (!im34dt05_filter_set_volume(f, volume)) {
        (void)im34dt05_filter_set_volume(f, IM34DT05_VOLUME_DEFAULT);
    }
    im34dt05_isr_filter_reset(f);
}

bool im34dt05_filter_set_volume(im34dt05_filter_t* f, uint8_t volume) {
    if (volume > IM34DT05_VOLUME_MAX) {
        return false;
    }
    // A zero tap in front (applied to the sample just older than the 37
    // the FIR uses), then the symmetric row: it also reads oldest first.
    f->fir[0] = 0;
    for (uint32_t k = 0; k < IM34DT05_FIR_TAPS; k++) {
        uint32_t b = SINC4_HALF[k < 19 ? k : IM34DT05_FIR_TAPS - 1 - k];
        f->fir[1 + k] =
            (int16_t)((b * volume * 65536u + IM34DT05_SINC4_SUM / 2) / IM34DT05_SINC4_SUM);
    }
    f->volume = volume;
    return true;
}

// --- Interrupt path ----------------------------------------------------------

void im34dt05_isr_filter_reset(im34dt05_filter_t* f) {
    f->cic_window = 0;
    f->fir_phase = 0;
    for (size_t i = 0; i < IM34DT05_FIR_HISTORY_MAX; i++) {
        f->history[i] = 0;
    }
    f->hp_prev_in = 0;
    f->hp_prev_out = 0;
}

IM34DT05_INLINE int16_t im34dt05_isr_sat16(int32_t value) {
#ifdef IM34DT05_FILTER_ACLE
    return (int16_t)__ssat(value, 16);
#else
    if (value > INT16_MAX) {
        return INT16_MAX;
    }
    if (value < INT16_MIN) {
        return INT16_MIN;
    }
    return (int16_t)value;
#endif
}

// A FIR sum back to 16 bits. |sum| <= 32768 * (sum of the taps, at most
// 393213) < 2^34, so sum >> 15 fits in 32 bits before the saturation.
IM34DT05_INLINE int16_t im34dt05_isr_fir_result(int64_t sum) {
    return im34dt05_isr_sat16((int32_t)(sum >> 15));
}

// Low (LuT1) and high (LuT2) halves of a packed table entry.
IM34DT05_INLINE int32_t im34dt05_isr_low_half(int32_t packed) {
    return (int16_t)(packed & 0xFFFF);
}

IM34DT05_INLINE int32_t im34dt05_isr_high_half(int32_t packed) {
    return packed >> 16;  // arithmetic shift: keeps the sign
}

// acc + x[0] * y[0] + x[1] * y[1], `x` and `y` 4-byte aligned: the SMLALD
// instruction on one 32-bit load of each pair.
IM34DT05_INLINE int64_t im34dt05_isr_mac2(const int16_t* x, const int16_t* y, int64_t acc) {
#ifdef IM34DT05_FILTER_ACLE
    typedef uint32_t im34dt05_pair_t __attribute__((may_alias, aligned(4)));
    return __smlald((int32_t)*(const im34dt05_pair_t*)x, (int32_t)*(const im34dt05_pair_t*)y, acc);
#else
    return acc + (int64_t)(x[0] * y[0]) + (int64_t)(x[1] * y[1]);
#endif
}

// Stage 1: one sinc3 output per PDM byte, `count` bytes read every
// `stride` bytes. `window` holds the last two bytes (newest in bits
// 16..23, previous in bits 8..15) and is updated. Kept out of the process
// function so that its loop has all the registers it needs.
static __attribute__((noinline)) IM34DT05_HOT void im34dt05_isr_sinc3(const im34dt05_tables_t* t,
                                                                      const uint8_t* pdm,
                                                                      size_t count, size_t stride,
                                                                      int16_t* out,
                                                                      uint32_t* window) {
    const int32_t* packed_table = t->packed;
    const int16_t* oldest_table = t->oldest;
    uint32_t newest = (*window >> 16) & 0xFF;
    uint32_t previous = (*window >> 8) & 0xFF;
    // Packed entry of the newest byte; sinc3 term of the low 6 bits of the
    // previous byte, the oldest one at the next byte.
    int32_t packed = packed_table[newest];
    int32_t oldest_term = oldest_table[previous];

    // Two bytes per turn: the second one's oldest byte is `newest`.
    const size_t step = 2 * stride;
    for (size_t pairs = count / 2; pairs > 0; pairs--) {
        uint32_t first = pdm[0];
        uint32_t second = pdm[stride];
        pdm += step;
        int32_t older_terms = im34dt05_isr_high_half(packed) + oldest_term;
        packed = packed_table[first];
        out[0] = im34dt05_isr_sat16(im34dt05_isr_low_half(packed) + older_terms);
        older_terms = im34dt05_isr_high_half(packed) + oldest_table[newest];
        packed = packed_table[second];
        out[1] = im34dt05_isr_sat16(im34dt05_isr_low_half(packed) + older_terms);
        out += 2;
        oldest_term = oldest_table[first];
        previous = first;
        newest = second;
    }
    if ((count & 1) != 0) {
        uint32_t next = *pdm;
        int32_t older_terms = im34dt05_isr_high_half(packed) + oldest_term;
        packed = packed_table[next];
        *out = im34dt05_isr_sat16(im34dt05_isr_low_half(packed) + older_terms);
        previous = newest;
        newest = next;
    }
    *window = (newest << 16) | (previous << 8);
}

// Stage 2: `outputs` FIR outputs from the sinc3 outputs in `cic` (4-byte
// aligned, oldest first), the window of output n starting at sample
// 10 * n. Two outputs per turn share the loads of the taps.
static __attribute__((noinline)) IM34DT05_HOT void im34dt05_isr_fir(const int16_t* cic,
                                                                    size_t outputs,
                                                                    const int16_t* taps,
                                                                    int16_t* out) {
    for (; outputs >= 2; outputs -= 2) {
        int64_t first = 0;
        int64_t second = 0;
#pragma GCC unroll 19
        for (size_t k = 0; k < IM34DT05_FIR_WINDOW; k += 2) {
            first = im34dt05_isr_mac2(cic + k, taps + k, first);
            second = im34dt05_isr_mac2(cic + IM34DT05_FIR_DECIMATION + k, taps + k, second);
        }
        out[0] = im34dt05_isr_fir_result(first);
        out[1] = im34dt05_isr_fir_result(second);
        out += 2;
        cic += 2 * IM34DT05_FIR_DECIMATION;
    }
    if (outputs != 0) {
        int64_t sum = 0;
#pragma GCC unroll 19
        for (size_t k = 0; k < IM34DT05_FIR_WINDOW; k += 2) {
            sum = im34dt05_isr_mac2(cic + k, taps + k, sum);
        }
        *out = im34dt05_isr_fir_result(sum);
    }
}

// Stage 3: y[n] = x[n] - x[n-1] + 0.98 y[n-1], in Q15 like ST's iir_hp():
// ((x - x1) * 2^15 + a * y1) >> 15 == (x - x1) + ((a * y1) >> 15), which
// fits in 32 bits.
IM34DT05_INLINE int16_t im34dt05_isr_high_pass(im34dt05_filter_t* f, int16_t sample) {
    int32_t out = ((int32_t)sample - f->hp_prev_in) +
                  ((IM34DT05_HP_FEEDBACK * (int32_t)f->hp_prev_out) >> 15);
    int16_t result = im34dt05_isr_sat16(out);
    f->hp_prev_in = sample;
    f->hp_prev_out = result;
    return result;
}

size_t im34dt05_isr_filter_process(im34dt05_filter_t* f, const uint8_t* pdm, size_t count,
                                   size_t stride, int16_t* pcm) {
    // sinc3 outputs: the kept history, then up to one block of new ones.
    // The FIR windows start at 0, 10, 20... (even: whole 32-bit pairs).
    int16_t cic[IM34DT05_FIR_HISTORY_MAX + IM34DT05_PDM_BYTES_PER_BLOCK]
        __attribute__((aligned(4)));
    size_t kept = IM34DT05_FIR_KEEP + f->fir_phase;
    for (size_t i = 0; i < kept; i++) {
        cic[i] = f->history[i];
    }

    size_t written = 0;
    while (count > 0) {
        size_t n = count < IM34DT05_PDM_BYTES_PER_BLOCK ? count : IM34DT05_PDM_BYTES_PER_BLOCK;
        im34dt05_isr_sinc3(f->tables, pdm, n, stride, cic + kept, &f->cic_window);
        pdm += n * stride;
        count -= n;

        // Stages 2 and 3: one PCM sample per complete FIR window.
        size_t total = kept + n;
        size_t outputs = 0;
        if (total >= IM34DT05_FIR_WINDOW) {
            outputs = (total - IM34DT05_FIR_WINDOW) / IM34DT05_FIR_DECIMATION + 1;
        }
        im34dt05_isr_fir(cic, outputs, f->fir, pcm + written);
        for (size_t i = 0; i < outputs; i++) {
            pcm[written + i] = im34dt05_isr_high_pass(f, pcm[written + i]);
        }
        written += outputs;

        // Keep the samples of the next windows (forward copy: the source
        // is after the destination).
        size_t start = outputs * IM34DT05_FIR_DECIMATION;
        kept = total - start;
        for (size_t i = 0; i < kept; i++) {
            cic[i] = cic[start + i];
        }
    }

    for (size_t i = 0; i < kept; i++) {
        f->history[i] = cic[i];
    }
    f->fir_phase = (uint8_t)(kept - IM34DT05_FIR_KEEP);
    return written;
}
