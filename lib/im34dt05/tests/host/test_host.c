// SPDX-License-Identifier: GPL-3.0-or-later
//
// Host tests of the portable C of the IMP34DT05 module (lib/im34dt05/cmod:
// filter, level, FFT and block pipeline), run by
// tests/test_im34dt05_host_mock.py:
//
//     test_host <case> <golden.txt>
//
// Each case returns 0 on success, or prints its first mismatch and
// returns 1. golden.txt holds the vectors of the spec's Annex A, produced
// by the Arduino driver (arduino-steami-lib, SteamiPdmFilter and
// SteamiIMP34DT05::processBlock()) compiled on the host. The generators
// below are those of arduino-steami-lib tests/native/test_im34dt05.

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "im34dt05_fft.h"
#include "im34dt05_filter.h"
#include "im34dt05_isr.h"
#include "im34dt05_level.h"

// ST's sinc3 lookup tables (LuT_Filter_SINC3_4_DEC_8.cpp), copied from
// arduino-steami-lib lib/im34dt05/src/SteamiPdmFilter.cpp.
static const int16_t ST_LUT1[256] = {
    -7680, -7552, -7296, -7168, -6912, -6784, -6528, -6400, -6400, -6272, -6016, -5888, -5632,
    -5504, -5248, -5120, -5760, -5632, -5376, -5248, -4992, -4864, -4608, -4480, -4480, -4352,
    -4096, -3968, -3712, -3584, -3328, -3200, -4992, -4864, -4608, -4480, -4224, -4096, -3840,
    -3712, -3712, -3584, -3328, -3200, -2944, -2816, -2560, -2432, -3072, -2944, -2688, -2560,
    -2304, -2176, -1920, -1792, -1792, -1664, -1408, -1280, -1024, -896,  -640,  -512,  -4096,
    -3968, -3712, -3584, -3328, -3200, -2944, -2816, -2816, -2688, -2432, -2304, -2048, -1920,
    -1664, -1536, -2176, -2048, -1792, -1664, -1408, -1280, -1024, -896,  -896,  -768,  -512,
    -384,  -128,  0,     256,   384,   -1408, -1280, -1024, -896,  -640,  -512,  -256,  -128,
    -128,  0,     256,   384,   640,   768,   1024,  1152,  512,   640,   896,   1024,  1280,
    1408,  1664,  1792,  1792,  1920,  2176,  2304,  2560,  2688,  2944,  3072,  -3072, -2944,
    -2688, -2560, -2304, -2176, -1920, -1792, -1792, -1664, -1408, -1280, -1024, -896,  -640,
    -512,  -1152, -1024, -768,  -640,  -384,  -256,  0,     128,   128,   256,   512,   640,
    896,   1024,  1280,  1408,  -384,  -256,  0,     128,   384,   512,   768,   896,   896,
    1024,  1280,  1408,  1664,  1792,  2048,  2176,  1536,  1664,  1920,  2048,  2304,  2432,
    2688,  2816,  2816,  2944,  3200,  3328,  3584,  3712,  3968,  4096,  512,   640,   896,
    1024,  1280,  1408,  1664,  1792,  1792,  1920,  2176,  2304,  2560,  2688,  2944,  3072,
    2432,  2560,  2816,  2944,  3200,  3328,  3584,  3712,  3712,  3840,  4096,  4224,  4480,
    4608,  4864,  4992,  3200,  3328,  3584,  3712,  3968,  4096,  4352,  4480,  4480,  4608,
    4864,  4992,  5248,  5376,  5632,  5760,  5120,  5248,  5504,  5632,  5888,  6016,  6272,
    6400,  6400,  6528,  6784,  6912,  7168,  7296,  7552,  7680,
};
static const int16_t ST_LUT2[256] = {
    -21504, -16128, -15616, -10240, -15360, -9984,  -9472,  -4096, -15360, -9984,  -9472,  -4096,
    -9216,  -3840,  -3328,  2048,   -15616, -10240, -9728,  -4352, -9472,  -4096,  -3584,  1792,
    -9472,  -4096,  -3584,  1792,   -3328,  2048,   2560,   7936,  -16128, -10752, -10240, -4864,
    -9984,  -4608,  -4096,  1280,   -9984,  -4608,  -4096,  1280,  -3840,  1536,   2048,   7424,
    -10240, -4864,  -4352,  1024,   -4096,  1280,   1792,   7168,  -4096,  1280,   1792,   7168,
    2048,   7424,   7936,   13312,  -16896, -11520, -11008, -5632, -10752, -5376,  -4864,  512,
    -10752, -5376,  -4864,  512,    -4608,  768,    1280,   6656,  -11008, -5632,  -5120,  256,
    -4864,  512,    1024,   6400,   -4864,  512,    1024,   6400,  1280,   6656,   7168,   12544,
    -11520, -6144,  -5632,  -256,   -5376,  0,      512,    5888,  -5376,  0,      512,    5888,
    768,    6144,   6656,   12032,  -5632,  -256,   256,    5632,  512,    5888,   6400,   11776,
    512,    5888,   6400,   11776,  6656,   12032,  12544,  17920, -17920, -12544, -12032, -6656,
    -11776, -6400,  -5888,  -512,   -11776, -6400,  -5888,  -512,  -5632,  -256,   256,    5632,
    -12032, -6656,  -6144,  -768,   -5888,  -512,   0,      5376,  -5888,  -512,   0,      5376,
    256,    5632,   6144,   11520,  -12544, -7168,  -6656,  -1280, -6400,  -1024,  -512,   4864,
    -6400,  -1024,  -512,   4864,   -256,   5120,   5632,   11008, -6656,  -1280,  -768,   4608,
    -512,   4864,   5376,   10752,  -512,   4864,   5376,   10752, 5632,   11008,  11520,  16896,
    -13312, -7936,  -7424,  -2048,  -7168,  -1792,  -1280,  4096,  -7168,  -1792,  -1280,  4096,
    -1024,  4352,   4864,   10240,  -7424,  -2048,  -1536,  3840,  -1280,  4096,   4608,   9984,
    -1280,  4096,   4608,   9984,   4864,   10240,  10752,  16128, -7936,  -2560,  -2048,  3328,
    -1792,  3584,   4096,   9472,   -1792,  3584,   4096,   9472,  4352,   9728,   10240,  15616,
    -2048,  3328,   3840,   9216,   4096,   9472,   9984,   15360, 4096,   9472,   9984,   15360,
    10240,  15616,  16128,  21504,
};
static const int16_t ST_LUT3[64] = {
    -3584, -896,  -1664, 1024,  -2304, 384,   -384,  2304,  -2816, -128,  -896,  1792,  -1536,
    1152,  384,   3072,  -3200, -512,  -1280, 1408,  -1920, 768,   0,     2688,  -2432, 256,
    -512,  2176,  -1152, 1536,  768,   3456,  -3456, -768,  -1536, 1152,  -2176, 512,   -256,
    2432,  -2688, 0,     -768,  1920,  -1408, 1280,  512,   3200,  -3072, -384,  -1152, 1536,
    -1792, 896,   128,   2816,  -2304, 384,   -384,  2304,  -1024, 1664,  896,   3584,
};
// ST's FIR taps (pdm2pcm.cpp, fir_taps), one row per volume, 37 taps,
// copied from arduino-steami-lib tests/native/test_im34dt05/test_main.cpp.
static const int16_t ST_FIR_TAPS[7][37] = {
    {0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
     0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0},
    {7,    26,   66,   131,  229,  367,  551,  786,  1081, 1442, 1848, 2281, 2720,
     3146, 3539, 3880, 4148, 4325, 4391, 4325, 4148, 3880, 3539, 3146, 2720, 2281,
     1848, 1442, 1081, 786,  551,  367,  229,  131,  66,   26,   7},
    {13,   52,   131,  262,  459,  734,  1101, 1573, 2163, 2884, 3696, 4561, 5439,
     6291, 7078, 7759, 8297, 8651, 8782, 8651, 8297, 7759, 7078, 6291, 5439, 4561,
     3696, 2884, 2163, 1573, 1101, 734,  459,  262,  131,  52,   13},
    {20,   79,    197,   393,   688,   1101,  1652,  2359,  3244,  4325,  5544, 6842, 8159,
     9437, 10617, 11639, 12445, 12976, 13173, 12976, 12445, 11639, 10617, 9437, 8159, 6842,
     5544, 4325,  3244,  2359,  1652,  1101,  688,   393,   197,   79,    20},
    {26,    105,   262,   524,   918,   1468,  2202,  3146,  4325,  5767,  7392,  9123,  10879,
     12583, 14156, 15519, 16594, 17302, 17564, 17302, 16594, 15519, 14156, 12583, 10879, 9123,
     7392,  5767,  4325,  3146,  2202,  1468,  918,   524,   262,   105,   26},
    {33,    131,   328,   655,   1147,  1835,  2753,  3932,  5407,  7209,  9241,  11403, 13599,
     15729, 17695, 19399, 20742, 21627, 21955, 21627, 20742, 19399, 17695, 15729, 13599, 11403,
     9241,  7209,  5407,  3932,  2753,  1835,  1147,  655,   328,   131,   33},
    {39,    157,   393,   786,   1376,  2202,  3303,  4719,  6488,  8651,  11089, 13684, 16318,
     18874, 21234, 23278, 24891, 25952, 26345, 25952, 24891, 23278, 21234, 18874, 16318, 13684,
     11089, 8651,  6488,  4719,  3303,  2202,  1376,  786,   393,   157,   39},
};

#define CHECK(cond, ...)                                     \
    do {                                                     \
        if (!(cond)) {                                       \
            printf("FAIL %s line %d: ", __func__, __LINE__); \
            printf(__VA_ARGS__);                             \
            printf("\n");                                    \
            return 1;                                        \
        }                                                    \
    } while (0)

#define PDM_RATE 1280000u
#define SAMPLE_RATE 16000u
// Warm-up, detection and settling: blocks before the first sample.
#define STARTUP_BLOCKS (IM34DT05_WARMUP_BLOCKS + IM34DT05_DETECT_BLOCKS + IM34DT05_SETTLE_BLOCKS)
// Warm-up and settling of the driver that gave the level lines of golden.txt.
// The blocks dropped since then come first: the samples are then the same.
#define GOLDEN_START_BLOCKS 30
#define LATER_WARMUP_BLOCKS (IM34DT05_WARMUP_BLOCKS + IM34DT05_SETTLE_BLOCKS - GOLDEN_START_BLOCKS)
// Bytes per slot of the block pipeline cases (250 ms).
#define STREAM_BYTES (IM34DT05_PDM_BYTES_PER_BLOCK * 250)
// Bytes per slot of the level inputs of Annex A.2 (420 ms).
#define LEVEL_BYTES (IM34DT05_PDM_BYTES_PER_BLOCK * 420)

static const float PI_D = 3.14159265358979f;

static im34dt05_tables_t tables;
// Work array of im34dt05_isr_filter_process(), as the stream holds it.
static int16_t filter_work[IM34DT05_FILTER_WORK] __attribute__((aligned(4)));

// --- Generators --------------------------------------------------------------

static uint32_t next_random(uint32_t* seed) {
    *seed = *seed * 1664525u + 1013904223u;
    return *seed >> 8;
}

static uint32_t fnv_add(uint32_t hash, const uint8_t* bytes, size_t n) {
    for (size_t i = 0; i < n; i++) {
        hash ^= bytes[i];
        hash *= 16777619u;
    }
    return hash;
}

static uint32_t fnv(const uint8_t* bytes, size_t n) {
    return fnv_add(2166136261u, bytes, n);
}

// FNV-1a of int16 samples, little-endian.
static uint32_t fnv_pcm(const int16_t* pcm, size_t n) {
    uint32_t hash = 2166136261u;
    for (size_t i = 0; i < n; i++) {
        uint16_t value = (uint16_t)pcm[i];
        uint8_t bytes[2] = {(uint8_t)(value & 0xFF), (uint8_t)(value >> 8)};
        hash = fnv_add(hash, bytes, 2);
    }
    return hash;
}

// PDM bytes (oldest bit in the MSB) of offset + amplitude * sin(2 pi f t),
// from a second-order sigma-delta modulator in double.
static uint8_t* pdm_sine(float frequency, float amplitude, size_t bytes, float offset) {
    uint8_t* out = calloc(bytes, 1);
    double integrator1 = 0.0;
    double integrator2 = 0.0;
    double feedback = 0.0;
    for (size_t n = 0; n < bytes * 8; n++) {
        double x = offset + amplitude * sin(2.0 * PI_D * frequency * (double)n / (double)PDM_RATE);
        integrator1 += x - feedback;
        integrator2 += integrator1 - feedback;
        int bit = integrator2 >= 0.0;
        feedback = bit ? 1.0 : -1.0;
        if (bit) {
            out[n / 8] |= (uint8_t)(0x80 >> (n % 8));
        }
    }
    return out;
}

static uint8_t* random_bytes(uint32_t* seed, size_t bytes) {
    uint8_t* out = malloc(bytes);
    for (size_t i = 0; i < bytes; i++) {
        out[i] = (uint8_t)next_random(seed);
    }
    return out;
}

// SAI frames: the microphone on `slot`, the other slot holding `idle`.
static uint8_t* sai_frames(const uint8_t* mic, size_t bytes, int slot, uint8_t idle) {
    uint8_t* out = malloc(2 * bytes);
    for (size_t i = 0; i < bytes; i++) {
        out[2 * i + slot] = mic[i];
        out[2 * i + 1 - slot] = idle;
    }
    return out;
}

// The whole stream through a new filter at `volume`.
static size_t filter_all(uint8_t volume, const uint8_t* pdm, size_t count, size_t stride,
                         int16_t* pcm) {
    im34dt05_filter_t filter;
    im34dt05_filter_init(&filter, &tables, volume);
    return im34dt05_isr_filter_process(&filter, pdm, count, stride, pcm, filter_work);
}

static float rms_of(const int16_t* pcm, size_t n) {
    uint64_t sum = 0;
    for (size_t i = 0; i < n; i++) {
        int32_t value = pcm[i];
        sum += (uint32_t)(value * value);
    }
    return sqrtf((float)sum / (float)n);
}

// --- Golden file -------------------------------------------------------------

#define GOLDEN_LINES 128
#define GOLDEN_LINE_SIZE 256

static char golden[GOLDEN_LINES][GOLDEN_LINE_SIZE];
static int golden_count;

static int load_golden(const char* path) {
    FILE* file = fopen(path, "r");
    if (file == NULL) {
        printf("FAIL cannot open %s\n", path);
        return 1;
    }
    while (golden_count < GOLDEN_LINES &&
           fgets(golden[golden_count], GOLDEN_LINE_SIZE, file) != NULL) {
        golden_count++;
    }
    fclose(file);
    return 0;
}

// Value of the `key=value` token of `line`, NULL when absent.
static const char* field(const char* line, const char* key) {
    size_t length = strlen(key);
    const char* p = line;
    while (*p != '\0') {
        while (*p == ' ' || *p == '\t') {
            p++;
        }
        if (strncmp(p, key, length) == 0 && p[length] == '=') {
            return p + length + 1;
        }
        while (*p != '\0' && *p != ' ' && *p != '\t') {
            p++;
        }
    }
    return NULL;
}

static uint32_t field_hex(const char* line, const char* key) {
    const char* value = field(line, key);
    return value == NULL ? 0 : (uint32_t)strtoul(value, NULL, 16);
}

static long field_int(const char* line, const char* key) {
    const char* value = field(line, key);
    return value == NULL ? -1 : strtol(value, NULL, 10);
}

static int starts_with(const char* line, const char* prefix) {
    return strncmp(line, prefix, strlen(prefix)) == 0;
}

// --- Filter: tables and properties -------------------------------------------

static int case_tables(void) {
    for (int i = 0; i < 256; i++) {
        uint32_t low = (uint16_t)ST_LUT1[i];
        uint32_t high = (uint16_t)ST_LUT2[i];
        int32_t packed = (int32_t)((high << 16) | low);
        CHECK(tables.packed[i] == packed, "packed[%d] = %08x, ST %08x", i,
              (unsigned)tables.packed[i], (unsigned)packed);
        CHECK(tables.oldest[i] == ST_LUT3[i & 0x3F], "oldest[%d] = %d, ST %d", i, tables.oldest[i],
              ST_LUT3[i & 0x3F]);
    }
    for (uint8_t v = 0; v <= IM34DT05_VOLUME_MAX; v++) {
        im34dt05_filter_t filter;
        im34dt05_filter_init(&filter, &tables, v);
        CHECK(filter.volume == v, "volume %u", v);
        CHECK(filter.fir[0] == 0, "row %u: padding tap %d", v, filter.fir[0]);
        for (int k = 0; k < IM34DT05_FIR_TAPS; k++) {
            CHECK(filter.fir[1 + k] == ST_FIR_TAPS[v][k], "row %u tap %d = %d, ST %d", v, k,
                  filter.fir[1 + k], ST_FIR_TAPS[v][k]);
        }
    }
    im34dt05_filter_t filter;
    im34dt05_filter_init(&filter, &tables, 3);
    CHECK(!im34dt05_filter_set_volume(&filter, IM34DT05_VOLUME_MAX + 1), "volume 7 accepted");
    CHECK(filter.volume == 3, "volume changed to %u", filter.volume);
    CHECK(filter.fir[19] == ST_FIR_TAPS[3][18], "row changed");
    im34dt05_filter_init(&filter, &tables, 200);
    CHECK(filter.volume == IM34DT05_VOLUME_DEFAULT, "init with volume 200 gave %u", filter.volume);
    return 0;
}

static int case_saturation(void) {
    // A 0xFF (0x00) window sums to +32768 (-32768): the sinc3 sum needs
    // the saturation to stay in 16 bits.
    int32_t full =
        (tables.packed[0xFF] & 0xFFFF) + (tables.packed[0xFF] >> 16) + tables.oldest[0xFF];
    int32_t empty =
        (int16_t)(tables.packed[0] & 0xFFFF) + (tables.packed[0] >> 16) + tables.oldest[0];
    CHECK(full == 32768 && empty == -32768, "table sums %d %d", (int)full, (int)empty);

    // Near full scale at volume 6 (gain 12) the output clips, it must not
    // wrap around to the opposite sign.
    uint8_t* pdm = pdm_sine(200.0f, 0.6f, 16000, 0.0f);
    int16_t pcm[1601];
    size_t n = filter_all(6, pdm, 16000, 1, pcm);
    CHECK(n == 1600, "n = %zu", n);
    int clipped = 0;
    for (size_t i = 400; i + 1 < n; i++) {
        if (pcm[i] == INT16_MAX || pcm[i] == INT16_MIN) {
            clipped++;
        }
        CHECK(abs(pcm[i + 1] - pcm[i]) < 40000, "jump at %zu: %d -> %d", i, pcm[i], pcm[i + 1]);
    }
    CHECK(clipped > 0, "no clipped sample");
    free(pdm);
    return 0;
}

static int case_block_sizes(void) {
    uint8_t* pdm = pdm_sine(700.0f, 0.3f, 3200, 0.0f);
    int16_t expected[321];
    size_t n = filter_all(IM34DT05_VOLUME_DEFAULT, pdm, 3200, 1, expected);
    CHECK(n == 320, "n = %zu", n);

    // Empty input: no sample.
    im34dt05_filter_t filter;
    im34dt05_filter_init(&filter, &tables, IM34DT05_VOLUME_DEFAULT);
    int16_t got[330];
    CHECK(im34dt05_isr_filter_process(&filter, pdm, 0, 1, got, filter_work) == 0, "empty input");

    const size_t sizes[] = {1, 7, 13, 160, 333};
    size_t written = 0;
    size_t offset = 0;
    for (size_t i = 0; offset < 3200; i++) {
        size_t chunk = sizes[i % 5];
        if (offset + chunk > 3200) {
            chunk = 3200 - offset;
        }
        // The work array keeps nothing between calls: scramble it.
        for (size_t k = 0; k < IM34DT05_FILTER_WORK; k++) {
            filter_work[k] = (int16_t)(0x5A5A + k);
        }
        written += im34dt05_isr_filter_process(&filter, pdm + offset, chunk, 1, got + written,
                                               filter_work);
        offset += chunk;
    }
    CHECK(written == n, "written = %zu", written);
    for (size_t i = 0; i < n; i++) {
        CHECK(got[i] == expected[i], "sample %zu: %d, whole %d", i, got[i], expected[i]);
    }
    free(pdm);
    return 0;
}

static int case_stride(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.25f, 1600, 0.0f);
    int16_t expected[161];
    size_t n = filter_all(IM34DT05_VOLUME_DEFAULT, mic, 1600, 1, expected);
    uint8_t* frames = sai_frames(mic, 1600, 1, 0xFF);
    int16_t got[161];
    size_t m = filter_all(IM34DT05_VOLUME_DEFAULT, frames + 1, 1600, 2, got);
    CHECK(n == 160 && m == n, "n = %zu, strided %zu", n, m);
    for (size_t i = 0; i < n; i++) {
        CHECK(got[i] == expected[i], "sample %zu: %d, direct %d", i, got[i], expected[i]);
    }
    free(mic);
    free(frames);
    return 0;
}

static int case_dc(void) {
    // A constant density (silence with an offset) decays to ~0 through
    // the high-pass filter.
    uint8_t* pdm = pdm_sine(0.0f, 0.0f, 16000, 0.2f);
    int16_t pcm[1601];
    size_t n = filter_all(IM34DT05_VOLUME_DEFAULT, pdm, 16000, 1, pcm);
    float rms = rms_of(pcm + n - 400, 400);
    CHECK(rms < 30.0f, "rms of the last 400 samples %f", (double)rms);
    free(pdm);
    return 0;
}

static int case_volume_gain(void) {
    // A 1 kHz sine at 10 % of full scale: the RMS after the filter is
    // 0.1 / sqrt(2) * 32768 * 2 * volume (DC gain of the FIR row).
    uint8_t* pdm = pdm_sine(1000.0f, 0.1f, 16000, 0.0f);
    for (uint8_t v = 1; v <= 3; v++) {
        int16_t pcm[1601];
        size_t n = filter_all(v, pdm, 16000, 1, pcm);
        float expected = 0.1f / 1.41421356f * 32768.0f * 2.0f * v;
        float rms = rms_of(pcm + 400, n - 400);
        CHECK(fabsf(rms - expected) <= expected * 0.05f, "volume %u: rms %f, expected %f", v,
              (double)rms, (double)expected);
    }
    free(pdm);
    return 0;
}

static int case_mute(void) {
    uint8_t* pdm = pdm_sine(1000.0f, 0.5f, 3200, 0.0f);
    int16_t pcm[321];
    size_t n = filter_all(0, pdm, 3200, 1, pcm);
    CHECK(n == 320, "n = %zu", n);
    for (size_t i = 0; i < n; i++) {
        CHECK(pcm[i] == 0, "sample %zu = %d at volume 0", i, pcm[i]);
    }
    free(pdm);
    return 0;
}

// --- Filter and FFT: golden vectors (Annex A.1) ------------------------------

static int check_filter_line(const char* line, const uint8_t* stream, size_t bytes, size_t stride,
                             uint8_t volume) {
    uint32_t in_fnv = fnv(stream, bytes * stride);
    CHECK(in_fnv == field_hex(line, "in_fnv"),
          "generator or libm difference (not a filter defect): in_fnv %08x in: %s",
          (unsigned)in_fnv, line);
    CHECK(field_int(line, "vol") == volume, "volume %u in: %s", volume, line);
    int16_t* pcm = malloc((bytes / IM34DT05_PDM_BYTES_PER_SAMPLE + 1) * sizeof(int16_t));
    size_t n = filter_all(volume, stream, bytes, stride, pcm);
    CHECK((long)n == field_int(line, "n"), "n = %zu in: %s", n, line);
    uint32_t out_fnv = fnv_pcm(pcm, n);
    CHECK(out_fnv == field_hex(line, "out_fnv"), "out_fnv %08x in: %s", (unsigned)out_fnv, line);
    const char* first = field(line, "first");
    if (first != NULL) {
        char* end = NULL;
        for (int i = 0; i < 6; i++) {
            long value = strtol(first, &end, 10);
            CHECK(pcm[i] == value, "first[%d] = %d in: %s", i, pcm[i], line);
            first = end + 1;
        }
    }
    const char* last = field(line, "last");
    if (last != NULL) {
        CHECK(pcm[n - 1] == strtol(last, NULL, 10), "last = %d in: %s", pcm[n - 1], line);
    }
    free(pcm);
    return 0;
}

static int case_filter_golden(void) {
    // random: LCG seed 2024 shared by the cases, v = 0..6 then stride 1, 2.
    uint8_t* random[7][2];
    uint32_t seed = 2024;
    for (int v = 0; v <= 6; v++) {
        for (int s = 0; s < 2; s++) {
            random[v][s] = random_bytes(&seed, 6400 * (size_t)(s + 1));
        }
    }
    // sd: LCG seed 7, f, a and off drawn in this order for each case.
    uint8_t* sd[12];
    seed = 7;
    for (int t = 0; t < 12; t++) {
        float frequency = 50.0f + (float)(next_random(&seed) % 7000);
        float amplitude = (float)(next_random(&seed) % 700) / 1000.0f;
        float offset = ((float)(next_random(&seed) % 200) - 100.0f) / 1000.0f;
        sd[t] = pdm_sine(frequency, amplitude, 8000, offset);
    }
    uint8_t* sine25 = pdm_sine(1000.0f, 0.25f, 16000, 0.0f);
    uint8_t* sine10 = pdm_sine(1000.0f, 0.1f, 16000, 0.0f);

    int lines = 0;
    for (int i = 0; i < golden_count; i++) {
        const char* line = golden[i];
        if (field(line, "win") != NULL || field(line, "in_fnv") == NULL || line[0] == '#') {
            continue;  // level lines (Annex A.2)
        }
        int failed = 1;
        if (starts_with(line, "random ")) {
            long v = field_int(line, "vol");
            long stride = field_int(line, "stride");
            CHECK(v >= 0 && v <= 6 && (stride == 1 || stride == 2), "bad line: %s", line);
            failed =
                check_filter_line(line, random[v][stride - 1], 6400, (size_t)stride, (uint8_t)v);
        } else if (starts_with(line, "sd ")) {
            long t = field_int(line, "t");
            CHECK(t >= 0 && t < 12, "bad line: %s", line);
            failed = check_filter_line(line, sd[t], 8000, 1, (uint8_t)(t % 7));
        } else if (starts_with(line, "sine1k_a0.25 ")) {
            failed = check_filter_line(line, sine25, 16000, 1, 5);
        } else if (starts_with(line, "sine1k_a0.1 ")) {
            failed = check_filter_line(line, sine10, 16000, 1, 1);
        } else {
            CHECK(0, "unknown line: %s", line);
        }
        if (failed) {
            return 1;
        }
        lines++;
    }
    CHECK(lines == 28, "%d filter lines, expected 28", lines);
    return 0;
}

static int case_fft_golden(void) {
    static float work[IM34DT05_FFT_WORK];
    int pairs = 0;
    for (int i = 0; i < golden_count; i++) {
        if (!starts_with(golden[i], "fft ")) {
            continue;
        }
        const char* p = golden[i] + 4;
        float frequency;
        float expected;
        int used;
        while (sscanf(p, " %f -> %f%n", &frequency, &expected, &used) == 2) {
            p += used;
            int16_t samples[IM34DT05_FFT_SIZE];
            for (int k = 0; k < IM34DT05_FFT_SIZE; k++) {
                samples[k] = (int16_t)lroundf(
                    8000.0f * sinf(2.0f * PI_D * frequency * (float)k / (float)SAMPLE_RATE));
            }
            float mean_square = -1.0f;
            float got = im34dt05_fft_dominant(samples, IM34DT05_FFT_SIZE, (float)SAMPLE_RATE, work,
                                              &mean_square);
            CHECK(fabsf(got - expected) <= 0.01f, "%.2f Hz: got %.4f, golden %.4f",
                  (double)frequency, (double)got, (double)expected);
            CHECK(fabsf(mean_square - 32e6f) < 0.5e6f, "%.2f Hz: mean square %f", (double)frequency,
                  (double)mean_square);
            pairs++;
        }
    }
    CHECK(pairs == 6, "%d fft pairs, expected 6", pairs);
    return 0;
}

static int case_fft_bad_sizes(void) {
    static float work[IM34DT05_FFT_WORK];
    static int16_t samples[1024];
    float mean_square = 0.0f;
    CHECK(isnan(im34dt05_fft_dominant(samples, 512, 16000.0f, work, &mean_square)),
          "512 zeros: not NAN");
    CHECK(mean_square == 0.0f, "512 zeros: mean square %f", (double)mean_square);
    for (int i = 0; i < 1024; i++) {
        samples[i] = (int16_t)lroundf(8000.0f * sinf(2.0f * PI_D * 1000.0f * (float)i / 16000.0f));
    }
    const size_t sizes[] = {8, 500, 1024, 0, 15, 768};
    for (size_t i = 0; i < sizeof(sizes) / sizeof(sizes[0]); i++) {
        mean_square = 0.0f;
        float got = im34dt05_fft_dominant(samples, sizes[i], 16000.0f, work, &mean_square);
        CHECK(isnan(got), "count %zu: %f, not NAN", sizes[i], (double)got);
        CHECK(isnan(mean_square), "count %zu: mean square %f", sizes[i], (double)mean_square);
    }
    // Smallest and largest sizes accepted; NULL mean square allowed.
    CHECK(!isnan(im34dt05_fft_dominant(samples, 16, 16000.0f, work, NULL)), "count 16");
    float got = im34dt05_fft_dominant(samples, 512, 16000.0f, work, NULL);
    CHECK(fabsf(got - 1000.0f) < 2.0f, "count 512: %f", (double)got);
    return 0;
}

// --- Block pipeline: level golden vectors (Annex A.2) ------------------------

static uint8_t* level_input[3];  // sine1k_a0.25, sine1k_a0.1, random11

static int make_level_inputs(void) {
    level_input[0] = pdm_sine(1000.0f, 0.25f, LEVEL_BYTES, 0.0f);
    level_input[1] = pdm_sine(1000.0f, 0.1f, LEVEL_BYTES, 0.0f);
    uint32_t seed = 11;
    level_input[2] = random_bytes(&seed, LEVEL_BYTES);
    for (int i = 0; i < golden_count; i++) {
        if (!starts_with(golden[i], "# in_fnv")) {
            continue;
        }
        const char* names[3] = {"sine1k_a0.25", "sine1k_a0.1", "random11"};
        for (int k = 0; k < 3; k++) {
            uint32_t got = fnv(level_input[k], LEVEL_BYTES);
            CHECK(got == field_hex(golden[i], names[k]),
                  "generator or libm difference: %s in_fnv %08x", names[k], (unsigned)got);
        }
        return 0;
    }
    CHECK(0, "no '# in_fnv' line in the golden file");
    return 1;
}

static const uint8_t* level_input_of(const char* line) {
    if (starts_with(line, "sine1k_a0.25 ")) {
        return level_input[0];
    }
    if (starts_with(line, "sine1k_a0.1 ")) {
        return level_input[1];
    }
    if (starts_with(line, "random11 ")) {
        return level_input[2];
    }
    return NULL;
}

typedef struct {
    size_t blocks;
    unsigned windows;
    uint32_t hash;
    float rms0;
    uint16_t peak0;
} level_run_t;

static im34dt05_stream_t stream;

// Feed the frames of `mic` (slot 0, slot 1 at 0x00) until `wanted` windows
// were published, one block per call or one half-buffer per call.
static level_run_t run_level(const uint8_t* mic, uint8_t volume, uint32_t window_ms,
                             unsigned wanted, int halves) {
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    im34dt05_stream_init(&stream, &tables, volume, IM34DT05_SLOT_AUTO, 0);
    im34dt05_level_set_window(&stream.level, window_ms * 16);
    level_run_t run = {0, 0, 2166136261u, 0.0f, 0};
    uint32_t last_seq = 0;
    size_t step = halves ? IM34DT05_BLOCKS_PER_HALF * IM34DT05_SAI_BYTES_PER_BLOCK
                         : IM34DT05_SAI_BYTES_PER_BLOCK;
    for (size_t pos = 0; pos < LATER_WARMUP_BLOCKS * IM34DT05_SAI_BYTES_PER_BLOCK; pos += step) {
        if (halves) {
            im34dt05_isr_half(&stream, frames + pos, 0, false);
        } else {
            im34dt05_isr_block(&stream, frames + pos, 0);
        }
    }
    uint32_t now = 0;
    for (size_t pos = 0; run.windows < wanted && pos + step <= 2 * LEVEL_BYTES; pos += step) {
        if (halves) {
            im34dt05_isr_half(&stream, frames + pos, now, false);
            now += IM34DT05_BLOCKS_PER_HALF;
            run.blocks += IM34DT05_BLOCKS_PER_HALF;
        } else {
            im34dt05_isr_block(&stream, frames + pos, (uint32_t)run.blocks);
            run.blocks++;
        }
        float mean_square;
        uint16_t peak;
        uint32_t seq = im34dt05_level_read(&stream.level, &mean_square, &peak);
        if (seq != last_seq) {
            last_seq = seq;
            float rms = sqrtf(mean_square);
            uint32_t bits;
            memcpy(&bits, &rms, sizeof(bits));
            uint8_t bytes[6] = {(uint8_t)bits,         (uint8_t)(bits >> 8), (uint8_t)(bits >> 16),
                                (uint8_t)(bits >> 24), (uint8_t)peak,        (uint8_t)(peak >> 8)};
            run.hash = fnv_add(run.hash, bytes, sizeof(bytes));
            if (run.windows == 0) {
                run.rms0 = rms;
                run.peak0 = peak;
            }
            run.windows++;
        }
    }
    free(frames);
    return run;
}

static unsigned windows_for(long window_ms) {
    return window_ms == 1 ? 20 : (window_ms == 10 ? 10 : 3);
}

static int case_level_golden(void) {
    if (make_level_inputs()) {
        return 1;
    }
    int lines = 0;
    for (int i = 0; i < golden_count; i++) {
        const char* line = golden[i];
        if (field(line, "win") == NULL) {
            continue;
        }
        const uint8_t* mic = level_input_of(line);
        long volume = field_int(line, "vol");
        long window_ms = field_int(line, "win");
        CHECK(mic != NULL && volume >= 1 && volume <= 6, "bad line: %s", line);
        unsigned wanted = windows_for(window_ms);
        level_run_t run = run_level(mic, (uint8_t)volume, (uint32_t)window_ms, wanted, 0);
        CHECK((long)run.blocks == field_int(line, "blocks"), "blocks %zu in: %s", run.blocks, line);
        CHECK((long)run.windows == field_int(line, "nwin"), "nwin %u in: %s", run.windows, line);
        CHECK(run.hash == field_hex(line, "lv_fnv"), "lv_fnv %08x in: %s", (unsigned)run.hash,
              line);
        uint32_t bits;
        memcpy(&bits, &run.rms0, sizeof(bits));
        CHECK(bits == field_hex(line, "rms0"), "rms0 %08x (%.4f) in: %s", (unsigned)bits,
              (double)run.rms0, line);
        CHECK((long)run.peak0 == field_int(line, "peak0"), "peak0 %u in: %s", run.peak0, line);
        CHECK(im34dt05_stream_slot(&stream) == field_int(line, "slot"), "slot %d in: %s",
              im34dt05_stream_slot(&stream), line);
        lines++;
    }
    CHECK(lines == 54, "%d level lines, expected 54", lines);
    return 0;
}

static int case_level_halves(void) {
    if (make_level_inputs()) {
        return 1;
    }
    int lines = 0;
    for (int i = 0; i < golden_count; i++) {
        const char* line = golden[i];
        if (field_int(line, "win") != 100) {
            continue;
        }
        const uint8_t* mic = level_input_of(line);
        long volume = field_int(line, "vol");
        CHECK(mic != NULL && volume >= 1 && volume <= 6, "bad line: %s", line);
        level_run_t run = run_level(mic, (uint8_t)volume, 100, 3, 1);
        CHECK(run.windows == 3, "%u windows in: %s", run.windows, line);
        CHECK(run.hash == field_hex(line, "lv_fnv"), "lv_fnv %08x in: %s", (unsigned)run.hash,
              line);
        CHECK(stream.dropped == 0, "dropped %u in: %s", (unsigned)stream.dropped, line);
        lines++;
    }
    CHECK(lines == 18, "%d win=100 lines, expected 18", lines);
    return 0;
}

// --- Block pipeline: losses, window, ring, slot -------------------------------

// Half-buffers of `frames` (cycled) at the ticks `times`, `flags` giving
// both_flags; return `dropped`.
static uint32_t run_halves(const uint8_t* frames, const uint32_t* times, const bool* flags, int n) {
    im34dt05_stream_init(&stream, &tables, 1, IM34DT05_SLOT_AUTO, times[0]);
    for (int i = 0; i < n; i++) {
        size_t pos = (size_t)i * IM34DT05_BLOCKS_PER_HALF * IM34DT05_SAI_BYTES_PER_BLOCK;
        im34dt05_isr_half(&stream, frames + pos, times[i], flags[i]);
    }
    return stream.dropped;
}

static int case_dropped(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.1f, LEVEL_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    const size_t half = IM34DT05_BLOCKS_PER_HALF * IM34DT05_SAI_BYTES_PER_BLOCK;

    // A late interrupt that finds its half intact is no loss (a gap of 5
    // to 9 ms, the flag of the other half not pending).
    const uint32_t late[5][3] = {{0, 4, 10}, {0, 4, 11}, {0, 4, 13}, {0, 4, 9}, {0, 4, 12}};
    const bool none[3] = {false, false, false};
    for (int k = 0; k < 5; k++) {
        uint32_t got = run_halves(frames, late[k], none, 3);
        CHECK(got == 0, "halves at 0, 4, %u: dropped %u", (unsigned)late[k][2], (unsigned)got);
    }
    // One half lost: the other flag is pending.
    const uint32_t regular[3] = {0, 4, 8};
    const bool third[3] = {false, false, true};
    uint32_t got = run_halves(frames, regular, third, 3);
    CHECK(got == 1, "both flags: dropped %u", (unsigned)got);
    // Several rounds lost, counted from the time, without double count.
    const uint32_t long_gap[3] = {0, 4, 16};
    got = run_halves(frames, long_gap, none, 3);
    CHECK(got == 2, "gap of 12 ms: dropped %u", (unsigned)got);
    const uint32_t gap10[3] = {0, 4, 14};
    got = run_halves(frames, gap10, third, 3);
    CHECK(got == 2, "gap of 10 ms and both flags: dropped %u", (unsigned)got);
    // The first half after init only takes the tick.
    const uint32_t first[2] = {100, 104};
    const bool first_flags[2] = {true, false};
    got = run_halves(frames, first, first_flags, 2);
    CHECK(got == 0, "first half: dropped %u", (unsigned)got);

    // Largest peak of the signal: 10 ms windows of the stream without loss.
    const size_t total_halves = 2 * LEVEL_BYTES / half;
    uint16_t signal_peak = 0;
    im34dt05_stream_init(&stream, &tables, 1, IM34DT05_SLOT_AUTO, 0);
    im34dt05_level_set_window(&stream.level, 160);
    uint32_t last_seq = 0;
    for (size_t h = 0; h < total_halves; h++) {
        im34dt05_isr_half(&stream, frames + h * half, (uint32_t)(4 * h), false);
        float mean_square;
        uint16_t peak;
        uint32_t seq = im34dt05_level_read(&stream.level, &mean_square, &peak);
        if (seq != last_seq && peak > signal_peak) {
            signal_peak = peak;
        }
        last_seq = seq;
    }
    CHECK(signal_peak > 1000, "signal peak %u", signal_peak);

    // The same stream with one half-buffer lost (its data skipped) once
    // the samples flow, in the middle of a level window.
    const size_t lost = (STARTUP_BLOCKS + 14) / IM34DT05_BLOCKS_PER_HALF;
    im34dt05_stream_init(&stream, &tables, 1, IM34DT05_SLOT_AUTO, 0);
    im34dt05_level_set_window(&stream.level, 160);
    last_seq = 0;
    unsigned after = 0;
    for (size_t h = 0; h < total_halves; h++) {
        if (h == lost) {
            continue;
        }
        bool loss = h == lost + 1;
        if (loss) {
            CHECK(im34dt05_stream_ready(&stream), "not ready before the loss");
            CHECK(stream.level.acc_count != 0, "no window in progress before the loss");
            im34dt05_ring_clear(&stream);
        }
        uint32_t seq_before = stream.level.seq;
        im34dt05_isr_half(&stream, frames + h * half, (uint32_t)(4 * h), loss);
        if (loss) {
            CHECK(stream.dropped == 1, "dropped %u", (unsigned)stream.dropped);
            // Restarted, then the 4 blocks of this half-buffer.
            CHECK(stream.settle == IM34DT05_SETTLE_BLOCKS - IM34DT05_BLOCKS_PER_HALF, "settle %u",
                  stream.settle);
            CHECK(!im34dt05_stream_ready(&stream), "ready right after the loss");
            CHECK(stream.level.acc_count == 0, "window in progress kept: %u samples",
                  (unsigned)stream.level.acc_count);
            CHECK(stream.level.seq == seq_before, "window published by the loss");
        }
        if (h == lost + (IM34DT05_SETTLE_BLOCKS + 10) / IM34DT05_BLOCKS_PER_HALF) {
            // 10 blocks after the settling: 160 samples equal to those of a
            // filter restarted at the loss.
            enum { SETTLE_SAMPLES = IM34DT05_SETTLE_BLOCKS * IM34DT05_SAMPLES_PER_BLOCK };
            int16_t reference[SETTLE_SAMPLES + 160 + 1];
            size_t n = filter_all(1, frames + (lost + 1) * half,
                                  (IM34DT05_SETTLE_BLOCKS + 10) * IM34DT05_PDM_BYTES_PER_BLOCK, 2,
                                  reference);
            int16_t got[161];
            CHECK(n == SETTLE_SAMPLES + 160 && im34dt05_ring_read(&stream, got, 161) == 160,
                  "samples after the loss: %zu", im34dt05_ring_available(&stream));
            for (int i = 0; i < 160; i++) {
                CHECK(got[i] == reference[SETTLE_SAMPLES + i],
                      "sample %d after the loss: %d, restarted %d", i, got[i],
                      reference[SETTLE_SAMPLES + i]);
            }
        }
        float mean_square;
        uint16_t peak;
        uint32_t seq = im34dt05_level_read(&stream.level, &mean_square, &peak);
        if (seq != last_seq && h > lost) {
            CHECK(peak <= signal_peak, "window %u after the loss: peak %u > signal %u",
                  (unsigned)seq, peak, signal_peak);
            after++;
        }
        last_seq = seq;
    }
    CHECK(stream.dropped == 1, "dropped %u at the end", (unsigned)stream.dropped);
    CHECK(after > 10, "%u windows after the loss", after);
    free(mic);
    free(frames);
    return 0;
}

static int case_window_change(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.1f, LEVEL_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    im34dt05_stream_init(&stream, &tables, 1, IM34DT05_SLOT_AUTO, 0);
    im34dt05_level_set_window(&stream.level, 1600);
    size_t block = 0;
    float mean_square = 0.0f;
    uint16_t peak = 0;
    while (im34dt05_level_read(&stream.level, &mean_square, &peak) == 0) {
        CHECK(block < STARTUP_BLOCKS + 101, "no window after %zu blocks", block);
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
        block++;
    }
    CHECK(stream.level.count == 1600, "first window: %u samples", (unsigned)stream.level.count);
    for (int i = 0; i < 50; i++, block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
    }
    CHECK(stream.level.acc_count == 800, "%u samples in progress",
          (unsigned)stream.level.acc_count);

    im34dt05_level_set_window(&stream.level, 160);
    unsigned delivered = 0;
    for (;;) {
        float ms;
        uint16_t pk;
        uint32_t seq = im34dt05_level_read(&stream.level, &ms, &pk);
        if (seq != 1) {
            CHECK(seq == 2, "seq %u", (unsigned)seq);
            break;
        }
        // The previous window stays readable until the next one.
        CHECK(memcmp(&ms, &mean_square, sizeof(ms)) == 0 && pk == peak,
              "previous window changed after %u samples", delivered);
        CHECK(delivered <= 160, "no window after %u samples", delivered);
        im34dt05_ring_clear(&stream);
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
        block++;
        delivered += (unsigned)im34dt05_ring_available(&stream);
    }
    CHECK(stream.level.count == 160, "next window: %u samples", (unsigned)stream.level.count);
    CHECK(delivered == 160, "next window after %u samples", delivered);
    free(mic);
    free(frames);
    return 0;
}

static int case_window_clamp(void) {
    im34dt05_level_t level;
    im34dt05_level_init(&level);
    CHECK(level.window == IM34DT05_LEVEL_WINDOW_DEFAULT, "default %u", (unsigned)level.window);
    float mean_square;
    uint16_t peak;
    CHECK(im34dt05_level_read(&level, &mean_square, &peak) == 0, "seq before the first window");
    im34dt05_level_set_window(&level, 8);
    CHECK(level.window == 16, "8 -> %u", (unsigned)level.window);
    int16_t samples[16] = {1000, -1000, 1000, -1000, 1000, -1000, 1000, -1000,
                           1000, -1000, 1000, -1000, 1000, -1000, 1000, -32768};
    im34dt05_isr_level_add(&level, samples, 16);
    CHECK(im34dt05_level_read(&level, &mean_square, &peak) == 1, "no window of 16");
    CHECK(peak == 32768, "peak %u", peak);
    CHECK(mean_square == (float)(15ull * 1000000ull + 32768ull * 32768ull) / 16.0f,
          "mean square %f", (double)mean_square);
    im34dt05_level_set_window(&level, 70000);
    CHECK(level.window == 64000, "70000 -> %u", (unsigned)level.window);
    CHECK(im34dt05_level_read(&level, &mean_square, &peak) == 1, "seq lost by set_window");
    im34dt05_level_set_window(&level, 1600);
    CHECK(level.window == 1600, "1600 -> %u", (unsigned)level.window);
    // seq skips 0 when it wraps around.
    level.seq = UINT32_MAX;
    im34dt05_level_set_window(&level, 16);
    im34dt05_isr_level_add(&level, samples, 16);
    CHECK(im34dt05_level_read(&level, &mean_square, &peak) == 1, "seq after wrap %u",
          (unsigned)level.seq);
    return 0;
}

static int case_ring(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.25f, STREAM_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, STREAM_BYTES, 0, 0x00);
    const size_t block_count = STREAM_BYTES / IM34DT05_PDM_BYTES_PER_BLOCK;
    // Forced slot 0: the main filter starts after the
    // warm-up, the first 10 blocks settle. Reference: that filter alone.
    int16_t* expected = malloc(block_count * IM34DT05_SAMPLES_PER_BLOCK * sizeof(int16_t));
    size_t start = IM34DT05_WARMUP_BLOCKS * IM34DT05_SAI_BYTES_PER_BLOCK;
    size_t n = filter_all(IM34DT05_VOLUME_DEFAULT, frames + start,
                          STREAM_BYTES - IM34DT05_WARMUP_BLOCKS * IM34DT05_PDM_BYTES_PER_BLOCK, 2,
                          expected);
    const int16_t* delivered = expected + IM34DT05_SETTLE_BLOCKS * IM34DT05_SAMPLES_PER_BLOCK;

    im34dt05_stream_init(&stream, &tables, IM34DT05_VOLUME_DEFAULT, 0, 0);
    size_t block = 0;
    for (; block < IM34DT05_WARMUP_BLOCKS + IM34DT05_SETTLE_BLOCKS; block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
    }
    CHECK(im34dt05_stream_ready(&stream), "forced slot: not ready after the settling");
    CHECK(im34dt05_ring_available(&stream) == 0, "samples during the settling");
    for (int i = 0; i < 4; i++, block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
    }
    CHECK(im34dt05_ring_available(&stream) == 64, "available %zu",
          im34dt05_ring_available(&stream));
    int16_t got[IM34DT05_RING_SAMPLES];
    CHECK(im34dt05_ring_read(&stream, got, 10) == 10, "read 10");
    CHECK(im34dt05_ring_read(&stream, got + 10, 100) == 54, "read the 54 others");
    CHECK(im34dt05_ring_available(&stream) == 0, "ring not empty");
    for (int i = 0; i < 64; i++) {
        CHECK(got[i] == delivered[i], "sample %d: %d, filter %d", i, got[i], delivered[i]);
    }

    // Fill the ring: 1 024 samples, no overrun.
    for (int i = 0; i < 64; i++, block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
    }
    CHECK(im34dt05_ring_available(&stream) == 1024 && stream.overruns == 0,
          "full ring: %zu samples, %u overruns", im34dt05_ring_available(&stream),
          (unsigned)stream.overruns);
    // Free 15: of the next 16 samples, the 16th (the 1 025th unread) is lost.
    CHECK(im34dt05_ring_read(&stream, got, 15) == 15, "read 15");
    im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
    block++;
    CHECK(stream.overruns == 1, "overruns %u", (unsigned)stream.overruns);
    CHECK(im34dt05_ring_available(&stream) == 1024, "available %zu",
          im34dt05_ring_available(&stream));
    CHECK(im34dt05_ring_read(&stream, got, 2000) == 1024, "read the full ring");
    for (int i = 0; i < 1024; i++) {
        CHECK(got[i] == delivered[79 + i], "full ring sample %d: %d, filter %d", i, got[i],
              delivered[79 + i]);
    }

    // 32-bit indexes across the wrap-around.
    stream.head = UINT32_MAX - 7;
    stream.tail = UINT32_MAX - 7;
    im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
    CHECK(im34dt05_ring_available(&stream) == 16, "available %zu across the wrap",
          im34dt05_ring_available(&stream));
    CHECK(im34dt05_ring_read(&stream, got, 10) == 10, "read across the wrap");
    size_t index = (block - IM34DT05_WARMUP_BLOCKS - IM34DT05_SETTLE_BLOCKS) * 16;
    CHECK(index + 16 <= n - IM34DT05_SETTLE_BLOCKS * 16, "reference too short");
    for (int i = 0; i < 10; i++) {
        CHECK(got[i] == delivered[index + i], "wrap sample %d", i);
    }
    im34dt05_ring_clear(&stream);
    CHECK(im34dt05_ring_available(&stream) == 0, "clear left %zu samples",
          im34dt05_ring_available(&stream));
    CHECK(im34dt05_ring_read(&stream, got, 10) == 0, "read after clear");
    free(expected);
    free(mic);
    free(frames);
    return 0;
}

static void feed_blocks(const uint8_t* frames, size_t blocks) {
    for (size_t b = 0; b < blocks; b++) {
        im34dt05_isr_block(&stream, frames + b * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)b);
    }
}

static int case_slot_detect(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.25f, STREAM_BYTES, 0.0f);
    for (int slot = 0; slot < 2; slot++) {
        for (int idle = 0; idle < 2; idle++) {
            uint8_t* frames = sai_frames(mic, STREAM_BYTES, slot, idle ? 0xFF : 0x00);
            im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
            feed_blocks(frames, STARTUP_BLOCKS - 1);
            CHECK(!im34dt05_stream_ready(&stream), "ready before %d blocks", STARTUP_BLOCKS);
            CHECK(im34dt05_ring_available(&stream) == 0, "samples before the settling ends");
            im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
            feed_blocks(frames, STARTUP_BLOCKS + 2);
            CHECK(im34dt05_stream_ready(&stream), "mic on slot %d: not ready", slot);
            CHECK(im34dt05_stream_slot(&stream) == slot, "mic on slot %d: found %d", slot,
                  im34dt05_stream_slot(&stream));
            CHECK(im34dt05_ring_available(&stream) == 2 * IM34DT05_SAMPLES_PER_BLOCK,
                  "available %zu", im34dt05_ring_available(&stream));
            free(frames);
        }
    }

    // A loud random stream on the undriven slot (bytes never flat): the
    // quieter slot is the microphone.
    uint8_t* quiet = pdm_sine(500.0f, 0.001f, STREAM_BYTES, 0.0f);
    for (int slot = 0; slot < 2; slot++) {
        uint8_t* frames = sai_frames(quiet, STREAM_BYTES, slot, 0x00);
        uint32_t seed = 1234;
        for (size_t i = 0; i < STREAM_BYTES; i++) {
            frames[2 * i + 1 - slot] = (uint8_t)(1 + next_random(&seed) % 254);
        }
        im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
        feed_blocks(frames, STARTUP_BLOCKS + 2);
        CHECK(im34dt05_stream_slot(&stream) == slot, "random slot: found %d, mic on %d",
              im34dt05_stream_slot(&stream), slot);
        free(frames);
    }

    // Both slots flat: no microphone.
    uint8_t* flat = calloc(2 * STREAM_BYTES, 1);
    im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
    feed_blocks(flat, STARTUP_BLOCKS + 2);
    CHECK(stream.slot_locked, "flat: detection not finished");
    CHECK(im34dt05_stream_slot(&stream) == IM34DT05_DETECT_NONE, "flat: slot %d",
          im34dt05_stream_slot(&stream));
    // Alive while blocks arrive, whatever they hold.
    CHECK(im34dt05_stream_alive(&stream, STARTUP_BLOCKS + 1 + IM34DT05_ALIVE_MS), "alive");
    CHECK(!im34dt05_stream_alive(&stream, STARTUP_BLOCKS + 2 + IM34DT05_ALIVE_MS), "not alive");
    free(flat);
    free(quiet);
    free(mic);
    return 0;
}

// The start measured on the boards: the output of the microphone begins far
// from zero, then comes back with a time constant of about 25 ms to a constant
// offset, over the noise of a quiet room. The first window reads the level of the
// next ones, with the detection of the slot or a known slot.
static int case_first_level(void) {
    uint8_t* mic = calloc(LEVEL_BYTES, 1);
    double integrator1 = 0.0;
    double integrator2 = 0.0;
    double feedback = 0.0;
    for (size_t n = 0; n < LEVEL_BYTES * 8; n++) {
        double t = (double)n / (double)PDM_RATE;
        double x = -0.07 - 0.16 * exp(-t / 0.025) + 0.0005 * sin(2.0 * PI_D * 500.0 * t);
        integrator1 += x - feedback;
        integrator2 += integrator1 - feedback;
        int bit = integrator2 >= 0.0;
        feedback = bit ? 1.0 : -1.0;
        if (bit) {
            mic[n / 8] |= (uint8_t)(0x80 >> (n % 8));
        }
    }
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    const uint8_t modes[2] = {IM34DT05_SLOT_AUTO, 0};
    for (int m = 0; m < 2; m++) {
        im34dt05_stream_init(&stream, &tables, IM34DT05_VOLUME_DEFAULT, modes[m], 0);
        im34dt05_level_set_window(&stream.level, 1600);
        float first = 0.0f;
        float second = 0.0f;
        uint32_t seq = 0;
        for (size_t block = 0; block < 420 && seq < 2; block++) {
            im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, 0);
            float mean_square;
            uint16_t peak;
            seq = im34dt05_level_read(&stream.level, &mean_square, &peak);
            if (seq == 1) {
                first = mean_square;
            } else if (seq == 2) {
                second = mean_square;
            }
        }
        CHECK(seq == 2, "mode %u: %u windows", modes[m], (unsigned)seq);
        float gap = 10.0f * log10f(first / second);
        CHECK(fabsf(gap) < 1.0f, "mode %u: first level %.1f dB above the next", modes[m],
              (double)gap);
    }
    free(frames);
    free(mic);
    return 0;
}

static int filter_is_clear(const im34dt05_filter_t* f) {
    if (f->cic_window != 0 || f->fir_phase != 0 || f->hp_prev_in != 0 || f->hp_prev_out != 0) {
        return 0;
    }
    for (int i = 0; i < IM34DT05_FIR_HISTORY_MAX; i++) {
        if (f->history[i] != 0) {
            return 0;
        }
    }
    return 1;
}

static int case_slot_forced(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.25f, STREAM_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, STREAM_BYTES, 0, 0x00);

    im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
    feed_blocks(frames, STARTUP_BLOCKS + 2);
    CHECK(im34dt05_stream_ready(&stream) && im34dt05_stream_slot(&stream) == 0, "detection");
    CHECK(!filter_is_clear(&stream.filter), "filter state empty while running");

    CHECK(!im34dt05_stream_set_slot(&stream, 2), "slot 2 accepted");
    CHECK(im34dt05_stream_slot(&stream) == 0, "slot changed by a refused value");

    // A change while ready: filter restarted, 10 blocks of settling.
    CHECK(im34dt05_stream_set_slot(&stream, 1), "slot 1 refused");
    CHECK(im34dt05_stream_slot(&stream) == 1, "slot %d", im34dt05_stream_slot(&stream));
    CHECK(stream.settle == IM34DT05_SETTLE_BLOCKS, "settle %u", stream.settle);
    CHECK(filter_is_clear(&stream.filter), "filter not reset");
    CHECK(!im34dt05_stream_ready(&stream), "ready during the settling");
    size_t before = im34dt05_ring_available(&stream);
    feed_blocks(frames, 1);
    CHECK(im34dt05_ring_available(&stream) == before, "sample delivered while settling");
    CHECK(stream.settle == IM34DT05_SETTLE_BLOCKS - 1, "settle %u", stream.settle);

    // The same slot again: nothing restarts.
    CHECK(im34dt05_stream_set_slot(&stream, 1), "slot 1 refused");
    CHECK(stream.settle == IM34DT05_SETTLE_BLOCKS - 1, "settle restarted: %u", stream.settle);

    // Automatic: detect at the next start, keep the slot meanwhile.
    CHECK(im34dt05_stream_set_slot(&stream, IM34DT05_SLOT_AUTO), "auto refused");
    CHECK(im34dt05_stream_slot(&stream) == 1, "auto changed the slot");
    CHECK(stream.slot_mode == IM34DT05_SLOT_AUTO && stream.redetect, "auto not recorded");
    CHECK(stream.slot_locked, "auto unlocked the running slot");

    // Forced at the start: no detection (warm-up and settling only).
    im34dt05_stream_init(&stream, &tables, 5, 1, 0);
    feed_blocks(frames, IM34DT05_WARMUP_BLOCKS + IM34DT05_SETTLE_BLOCKS);
    CHECK(im34dt05_stream_ready(&stream) && im34dt05_stream_slot(&stream) == 1,
          "forced slot 1 at the start");
    free(mic);
    free(frames);
    return 0;
}

// A volume change while running: the window in progress is dropped, the
// last completed window keeps the volume it was measured at, and the next
// one holds samples of the new volume only.
static int case_volume_change(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.1f, LEVEL_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    im34dt05_stream_init(&stream, &tables, 5, IM34DT05_SLOT_AUTO, 0);
    CHECK(stream.level.acc_volume == 5, "volume of the first window %u", stream.level.acc_volume);
    im34dt05_level_set_window(&stream.level, 1600);
    size_t block = 0;
    float mean_square = 0.0f;
    uint16_t peak = 0;
    while (im34dt05_level_read(&stream.level, &mean_square, &peak) == 0) {
        CHECK(block < STARTUP_BLOCKS + 101, "no window after %zu blocks", block);
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
        block++;
    }
    CHECK(stream.level.volume == 5, "first window measured at volume %u", stream.level.volume);
    for (int i = 0; i < 50; i++, block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
    }
    CHECK(stream.level.acc_count == 800, "%u samples in progress",
          (unsigned)stream.level.acc_count);

    // The same volume changes nothing.
    CHECK(im34dt05_stream_set_volume(&stream, 5), "volume 5 refused");
    CHECK(stream.level.acc_count == 800, "same volume dropped the window in progress");

    // Out of range: refused, nothing changes.
    CHECK(!im34dt05_stream_set_volume(&stream, 7), "volume 7 accepted");
    CHECK(stream.filter.volume == 5 && stream.level.acc_count == 800, "volume 7 changed state");

    CHECK(im34dt05_stream_set_volume(&stream, 1), "volume 1 refused");
    CHECK(stream.filter.volume == 1, "filter volume %u", stream.filter.volume);
    CHECK(stream.level.acc_count == 0, "window in progress kept: %u samples",
          (unsigned)stream.level.acc_count);
    float ms;
    uint16_t pk;
    CHECK(im34dt05_level_read(&stream.level, &ms, &pk) == 1, "last window lost");
    CHECK(memcmp(&ms, &mean_square, sizeof(ms)) == 0 && pk == peak, "last window changed");
    CHECK(stream.level.volume == 5, "last window volume %u", stream.level.volume);

    // The next window: 1600 samples, all delivered after the change.
    unsigned delivered = 0;
    im34dt05_ring_clear(&stream);
    while (im34dt05_level_read(&stream.level, &ms, &pk) == 1) {
        CHECK(delivered <= 1600, "no window after %u samples", delivered);
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
        block++;
        delivered += (unsigned)im34dt05_ring_available(&stream);
        im34dt05_ring_clear(&stream);
    }
    CHECK(stream.level.seq == 2, "seq %u", (unsigned)stream.level.seq);
    CHECK(delivered == 1600, "next window after %u samples", delivered);
    CHECK(stream.level.count == 1600, "next window: %u samples", (unsigned)stream.level.count);
    CHECK(stream.level.volume == 1, "next window measured at volume %u", stream.level.volume);
    free(mic);
    free(frames);
    return 0;
}

// A slot change while running restarts the filter and drops the level
// window in progress: no window mixes the samples of two slots.
static int case_slot_change_level(void) {
    uint8_t* mic = pdm_sine(1000.0f, 0.1f, LEVEL_BYTES, 0.0f);
    uint8_t* frames = sai_frames(mic, LEVEL_BYTES, 0, 0x00);
    im34dt05_stream_init(&stream, &tables, 5, 0, 0);
    im34dt05_level_set_window(&stream.level, 1600);
    size_t block = 0;
    float mean_square;
    uint16_t peak;
    while (im34dt05_level_read(&stream.level, &mean_square, &peak) == 0) {
        CHECK(block < STARTUP_BLOCKS + 101, "no window after %zu blocks", block);
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
        block++;
    }
    for (int i = 0; i < 50; i++, block++) {
        im34dt05_isr_block(&stream, frames + block * IM34DT05_SAI_BYTES_PER_BLOCK, (uint32_t)block);
    }
    CHECK(stream.level.acc_count == 800, "%u samples in progress",
          (unsigned)stream.level.acc_count);
    CHECK(im34dt05_stream_set_slot(&stream, 0), "slot 0 refused");
    CHECK(stream.level.acc_count == 800, "the same slot dropped the window in progress");
    CHECK(im34dt05_stream_set_slot(&stream, 1), "slot 1 refused");
    CHECK(stream.level.acc_count == 0, "window in progress kept: %u samples",
          (unsigned)stream.level.acc_count);
    CHECK(stream.level.seq == 1, "last window lost");
    free(mic);
    free(frames);
    return 0;
}

// The choice of frequency() between the C stack and the heap.
static int case_stack_fits(void) {
    const size_t arrays = IM34DT05_FFT_SAMPLES_BYTES + IM34DT05_FFT_WORK_BYTES;
    const size_t limit = 15 * 1024;  // 16 KB stack, 1 KB of MICROPY_STACK_CHECK_MARGIN
    CHECK(arrays == 5120, "arrays of %zu bytes", arrays);
    CHECK(IM34DT05_FFT_STACK_MARGIN == 3072, "margin %d", IM34DT05_FFT_STACK_MARGIN);
    // A shallow call: the stack.
    CHECK(im34dt05_fft_stack_fits(0, limit, arrays), "empty stack refused");
    CHECK(im34dt05_fft_stack_fits(1024, limit, arrays), "1 KB used refused");
    // Exactly the arrays and the margin left: still the stack.
    size_t edge = limit - arrays - IM34DT05_FFT_STACK_MARGIN;
    CHECK(edge == 7168, "edge at %zu bytes", edge);
    CHECK(im34dt05_fft_stack_fits(edge, limit, arrays), "edge refused");
    // One byte deeper, or anything deeper: the heap.
    CHECK(!im34dt05_fft_stack_fits(edge + 1, limit, arrays), "past the edge accepted");
    CHECK(!im34dt05_fft_stack_fits(limit - 100, limit, arrays), "near the limit accepted");
    CHECK(!im34dt05_fft_stack_fits(limit, limit, arrays), "at the limit accepted");
    CHECK(!im34dt05_fft_stack_fits(limit + 100, limit, arrays), "past the limit accepted");
    // The work array alone (dominant()) fits 1 KB deeper.
    CHECK(im34dt05_fft_stack_fits(edge + 1024, limit, IM34DT05_FFT_WORK_BYTES),
          "work array alone refused");
    CHECK(!im34dt05_fft_stack_fits(edge + 1025, limit, IM34DT05_FFT_WORK_BYTES),
          "work array alone past its edge accepted");
    return 0;
}

// --- Main --------------------------------------------------------------------

typedef struct {
    const char* name;
    int (*run)(void);
} test_case_t;

static const test_case_t CASES[] = {
    {"tables", case_tables},
    {"saturation", case_saturation},
    {"block_sizes", case_block_sizes},
    {"stride", case_stride},
    {"dc", case_dc},
    {"volume_gain", case_volume_gain},
    {"mute", case_mute},
    {"filter_golden", case_filter_golden},
    {"fft_golden", case_fft_golden},
    {"fft_bad_sizes", case_fft_bad_sizes},
    {"level_golden", case_level_golden},
    {"level_halves", case_level_halves},
    {"dropped", case_dropped},
    {"window_change", case_window_change},
    {"window_clamp", case_window_clamp},
    {"ring", case_ring},
    {"slot_detect", case_slot_detect},
    {"first_level", case_first_level},
    {"slot_forced", case_slot_forced},
    {"volume_change", case_volume_change},
    {"slot_change_level", case_slot_change_level},
    {"stack_fits", case_stack_fits},
};

int main(int argc, char** argv) {
    if (argc != 3) {
        printf("usage: %s <case> <golden.txt>\n", argv[0]);
        return 2;
    }
    if (load_golden(argv[2])) {
        return 1;
    }
    im34dt05_tables_init(&tables);
    for (size_t i = 0; i < sizeof(CASES) / sizeof(CASES[0]); i++) {
        if (strcmp(argv[1], CASES[i].name) == 0) {
            int failed = CASES[i].run();
            printf("%s %s\n", failed ? "FAIL" : "PASS", CASES[i].name);
            return failed;
        }
    }
    printf("unknown case %s\n", argv[1]);
    return 2;
}
