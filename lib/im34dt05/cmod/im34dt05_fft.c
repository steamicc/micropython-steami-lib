// SPDX-License-Identifier: GPL-3.0-or-later
//
// Dominant frequency of the STeaMi IMP34DT05 module. Ported line by line
// from the Arduino driver (arduino-steami-lib,
// lib/im34dt05/src/SteamiIMP34DT05.cpp, computeDominantFrequency(),
// lines 591-685), with the work arrays given by the caller instead of the
// stack. Runs outside the interrupt.

#include "im34dt05_fft.h"

#include <math.h>

#define IM34DT05_FFT_MIN_SIZE 16

static const float PI_F = 3.14159265358979f;

bool im34dt05_fft_stack_fits(size_t used, size_t limit, size_t bytes) {
    return used < limit && limit - used >= bytes + IM34DT05_FFT_STACK_MARGIN;
}

float im34dt05_fft_dominant(const int16_t* samples, size_t count, float fs, float* work,
                            float* mean_square) {
    if (count < IM34DT05_FFT_MIN_SIZE || count > IM34DT05_FFT_SIZE || (count & (count - 1)) != 0) {
        if (mean_square != NULL) {
            *mean_square = NAN;
        }
        return NAN;
    }

    float* re = work;
    float* im = work + IM34DT05_FFT_SIZE;

    // Mean of the squares, as the level computes it.
    if (mean_square != NULL) {
        uint64_t squares = 0;
        for (size_t i = 0; i < count; i++) {
            int32_t value = samples[i];
            squares += (uint32_t)(value * value);
        }
        *mean_square = (float)squares / (float)count;
    }

    // Remove the mean, apply a Hann window.
    float mean = 0.0f;
    for (size_t i = 0; i < count; i++) {
        mean += samples[i];
    }
    mean /= (float)count;
    for (size_t i = 0; i < count; i++) {
        float window = 0.5f - 0.5f * cosf(2.0f * PI_F * (float)i / (float)count);
        re[i] = ((float)samples[i] - mean) * window;
        im[i] = 0.0f;
    }

    // In-place radix-2 FFT: bit-reversal permutation, then butterflies.
    for (size_t i = 1, j = 0; i < count; i++) {
        size_t bit = count >> 1;
        while ((j & bit) != 0) {
            j ^= bit;
            bit >>= 1;
        }
        j ^= bit;
        if (i < j) {
            float t = re[i];
            re[i] = re[j];
            re[j] = t;
            t = im[i];
            im[i] = im[j];
            im[j] = t;
        }
    }
    for (size_t len = 2; len <= count; len <<= 1) {
        float angle = -2.0f * PI_F / (float)len;
        float step_re = cosf(angle);
        float step_im = sinf(angle);
        for (size_t start = 0; start < count; start += len) {
            float w_re = 1.0f;
            float w_im = 0.0f;
            for (size_t k = 0; k < len / 2; k++) {
                size_t a = start + k;
                size_t b = a + len / 2;
                float v_re = re[b] * w_re - im[b] * w_im;
                float v_im = re[b] * w_im + im[b] * w_re;
                re[b] = re[a] - v_re;
                im[b] = im[a] - v_im;
                re[a] += v_re;
                im[a] += v_im;
                float next_re = w_re * step_re - w_im * step_im;
                w_im = w_re * step_im + w_im * step_re;
                w_re = next_re;
            }
        }
    }

    // Strongest bin, DC excluded. Reuse re[] for the power spectrum.
    size_t half = count / 2;
    for (size_t k = 0; k <= half; k++) {
        re[k] = re[k] * re[k] + im[k] * im[k];
    }
    size_t best = 1;
    for (size_t k = 2; k < half; k++) {
        if (re[k] > re[best]) {
            best = k;
        }
    }
    if (!(re[best] > 0.0f)) {
        return NAN;  // silence
    }

    // Gaussian interpolation between the neighbours (exact for the
    // Gaussian-like main lobe of the Hann window).
    const float tiny = 1e-20f;
    float left = logf(re[best - 1] + tiny);
    float centre = logf(re[best] + tiny);
    float right = logf(re[best + 1] + tiny);
    float denominator = left - 2.0f * centre + right;
    float offset = 0.0f;
    if (denominator < 0.0f) {
        offset = 0.5f * (left - right) / denominator;
        if (offset > 0.5f) {
            offset = 0.5f;
        } else if (offset < -0.5f) {
            offset = -0.5f;
        }
    }
    return ((float)best + offset) * fs / (float)count;
}
