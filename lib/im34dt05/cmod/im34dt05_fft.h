// SPDX-License-Identifier: GPL-3.0-or-later
//
// Dominant frequency of the STeaMi IMP34DT05 module: the algorithm of the
// Arduino driver (arduino-steami-lib, computeDominantFrequency()), with
// the work arrays supplied by the caller. Pure C, builds on the host.

#ifndef IM34DT05_FFT_H
#define IM34DT05_FFT_H

#include <stddef.h>
#include <stdint.h>

// Samples analysed by the module (32 ms at 16 kHz), also the largest
// size accepted.
#define IM34DT05_FFT_SIZE 512
// Floats of the work array: real and imaginary parts.
#define IM34DT05_FFT_WORK (2 * IM34DT05_FFT_SIZE)

// Frequency in Hz of the strongest bin of `samples` (mean removed, Hann
// window, radix-2 FFT, bins 1 to count / 2 - 1, Gaussian interpolation).
// `work` holds IM34DT05_FFT_WORK floats. Returns NAN when `count` is not
// a power of two from 16 to 512, or when the spectrum is flat (silence).
// When `mean_square` is not NULL, sets it to the mean of the squares of
// the samples ((float) of the 64-bit sum / (float) count, as the level),
// NAN when `count` is refused.
float im34dt05_fft_dominant(const int16_t* samples, size_t count, float fs, float* work,
                            float* mean_square);

#endif  // IM34DT05_FFT_H
