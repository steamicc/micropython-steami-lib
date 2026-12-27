// SPDX-License-Identifier: GPL-3.0-or-later
//
// _im34dt05: private MicroPython module of the STeaMi IMP34DT05 PDM
// microphone, used by the im34dt05 driver. One microphone object, held by
// a root pointer while its buffers exist; the DMA interrupt feeds its
// stream (im34dt05_isr.c) through im34dt05_sai.c.
//
// Errors: OSError(ETIMEDOUT) when no DMA interrupt brings the stream up
// within 300 ms, OSError(ENODEV) when the data line stays flat (no
// microphone answers), MemoryError when the heap lacks the buffers (after
// a full ordered stop), ValueError for an argument out of range and
// TypeError for a buffer that is not array('h').

#include <math.h>

#include "im34dt05_fft.h"
#include "im34dt05_sai.h"
#include "py/cstack.h"
#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/runtime.h"

// Start: the stream must be up within this delay (146 blocks are needed).
#define IM34DT05_START_TIMEOUT_MS 300
// Blocking reads wait for their samples plus this margin.
#define IM34DT05_READ_MARGIN_MS 100
#define IM34DT05_SAMPLES_PER_MS 16
#define IM34DT05_SAMPLE_RATE 16000

// Settings, kept while no object exists and applied at each start.
// __init__ resets them, as a soft reset leaves the C statics as they were.
static uint8_t im34dt05_volume = IM34DT05_VOLUME_DEFAULT;
static uint32_t im34dt05_window = IM34DT05_LEVEL_WINDOW_DEFAULT;
static uint8_t im34dt05_slot_mode = IM34DT05_SLOT_AUTO;
static uint8_t im34dt05_slot = 0;

MP_REGISTER_ROOT_POINTER(struct _im34dt05_obj_t* im34dt05_obj);

static const mp_obj_type_t im34dt05_type;

// The object with its buffers, or NULL.
static im34dt05_obj_t* im34dt05_get(void) {
    return MP_STATE_PORT(im34dt05_obj);
}

// The object while samples flow, or NULL.
static im34dt05_obj_t* im34dt05_live(void) {
    im34dt05_obj_t* o = MP_STATE_PORT(im34dt05_obj);
    return (o != NULL && o->running) ? o : NULL;
}

// --- Lifecycle ---------------------------------------------------------------

// The whole ordered stop of spec 4.3: hardware (steps 1 to 5), then the
// root pointer, then the buffers. Safe on a partial start and twice.
static void im34dt05_release(im34dt05_obj_t* o) {
    im34dt05_sai_stop(o);
    o->running = false;
    if (o->stream != NULL && o->stream->slot_locked) {
        im34dt05_slot = o->stream->slot;
    }
    if (MP_STATE_PORT(im34dt05_obj) == o) {
        MP_STATE_PORT(im34dt05_obj) = NULL;
    }
    if (o->stream != NULL) {
        m_del_obj(im34dt05_stream_t, o->stream);
        o->stream = NULL;
    }
    if (o->tables != NULL) {
        m_del_obj(im34dt05_tables_t, o->tables);
        o->tables = NULL;
    }
    if (o->dma_buf != NULL) {
        m_del(uint8_t, o->dma_buf, IM34DT05_DMA_BYTES);
        o->dma_buf = NULL;
    }
}

// Reset the stream, start the hardware and wait until the first samples
// flow; raises OSError on failure (the caller stops the hardware).
static void im34dt05_run(im34dt05_obj_t* o) {
    im34dt05_stream_init(o->stream, o->tables, im34dt05_volume, im34dt05_slot_mode,
                         mp_hal_ticks_ms());
    im34dt05_level_set_window(&o->stream->level, im34dt05_window);
    if (!im34dt05_sai_start(o)) {
        mp_raise_OSError(MP_ETIMEDOUT);  // no clock, so no DMA interrupt
    }
    o->running = true;

    uint32_t start = mp_hal_ticks_ms();
    for (;;) {
        if (im34dt05_live() != o) {
            mp_raise_OSError(MP_ETIMEDOUT);  // stopped meanwhile (scheduler)
        }
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        bool ready = im34dt05_stream_ready(o->stream);
        MICROPY_END_ATOMIC_SECTION(state);
        if (ready) {
            break;
        }
        if (mp_hal_ticks_ms() - start > IM34DT05_START_TIMEOUT_MS) {
            mp_raise_OSError(MP_ETIMEDOUT);
        }
        mp_event_wait_ms(1);
    }
    if (im34dt05_stream_slot(o->stream) == IM34DT05_DETECT_NONE) {
        mp_raise_OSError(MP_ENODEV);
    }
    im34dt05_slot = o->stream->slot;
}

// Restart the stream of an object powered off: same buffers, same DMA
// channel. On failure or Ctrl-C, back to powered off, then re-raise.
static void im34dt05_power_on(im34dt05_obj_t* o) {
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        im34dt05_run(o);
        nlr_pop();
    } else {
        im34dt05_sai_sleep(o);
        o->running = false;
        nlr_jump(nlr.ret_val);
    }
}

static mp_obj_t im34dt05_start(size_t n_args, const mp_obj_t* args) {
    mp_int_t slot = n_args > 0 ? mp_obj_get_int(args[0]) : IM34DT05_SLOT_AUTO;
    if (slot != 0 && slot != 1 && slot != IM34DT05_SLOT_AUTO) {
        mp_raise_ValueError(MP_ERROR_TEXT("slot"));
    }
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL && o->running) {
        return MP_OBJ_NEW_SMALL_INT(o->stream->slot);  // idempotent
    }
    im34dt05_slot_mode = (uint8_t)slot;
    if (o != NULL) {
        im34dt05_power_on(o);  // powered off: keep the buffers
        return MP_OBJ_NEW_SMALL_INT(o->stream->slot);
    }

    o = mp_obj_malloc_with_finaliser(im34dt05_obj_t, &im34dt05_type);
    o->dma_buf = NULL;
    o->tables = NULL;
    o->stream = NULL;
    o->dma_ready = false;
    o->dma_on = false;
    o->sai_on = false;
    o->running = false;
#ifdef IM34DT05_DIAG
    o->stat_blocks = 0;
    o->stat_cycles = 0;
    o->stat_max = 0;
#endif
    MP_STATE_PORT(im34dt05_obj) = o;  // rooted before the DMA starts

    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        o->dma_buf = m_new(uint8_t, IM34DT05_DMA_BYTES);
        o->tables = m_new_obj(im34dt05_tables_t);
        o->stream = m_new_obj(im34dt05_stream_t);
        im34dt05_tables_init(o->tables);
        im34dt05_run(o);
        nlr_pop();
    } else {
        im34dt05_release(o);  // Ctrl-C, MemoryError or OSError
        nlr_jump(nlr.ret_val);
    }
    return MP_OBJ_NEW_SMALL_INT(o->stream->slot);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(im34dt05_start_obj, 0, 1, im34dt05_start);

static mp_obj_t im34dt05_stop(void) {
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        im34dt05_release(o);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_stop_obj, im34dt05_stop);

static mp_obj_t im34dt05_power(mp_obj_t on_in) {
    im34dt05_obj_t* o = im34dt05_get();
    if (o == NULL) {
        return mp_const_none;  // nothing started
    }
    if (mp_obj_is_true(on_in)) {
        if (!o->running) {
            im34dt05_power_on(o);
        }
    } else if (o->running) {
        im34dt05_sai_sleep(o);
        o->running = false;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(im34dt05_power_obj, im34dt05_power);

static mp_obj_t im34dt05_running(void) {
    return mp_obj_new_bool(im34dt05_live() != NULL);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_running_obj, im34dt05_running);

static mp_obj_t im34dt05_alive(void) {
    im34dt05_obj_t* o = im34dt05_live();
    if (o == NULL) {
        return mp_const_false;
    }
    mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool alive = im34dt05_stream_alive(o->stream, mp_hal_ticks_ms());
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_obj_new_bool(alive);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_alive_obj, im34dt05_alive);

// --- Slot, volume, window ----------------------------------------------------

static mp_obj_t im34dt05_set_slot(mp_obj_t slot_in) {
    mp_int_t slot = mp_obj_get_int(slot_in);
    if (slot != 0 && slot != 1 && slot != IM34DT05_SLOT_AUTO) {
        return mp_const_false;
    }
    im34dt05_slot_mode = (uint8_t)slot;
    if (slot != IM34DT05_SLOT_AUTO) {
        im34dt05_slot = (uint8_t)slot;
    }
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        (void)im34dt05_stream_set_slot(o->stream, (uint8_t)slot);
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return mp_const_true;
}
static MP_DEFINE_CONST_FUN_OBJ_1(im34dt05_set_slot_obj, im34dt05_set_slot);

static mp_obj_t im34dt05_slot_get(void) {
    im34dt05_obj_t* o = im34dt05_get();
    return MP_OBJ_NEW_SMALL_INT(o != NULL ? o->stream->slot : im34dt05_slot);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_slot_obj, im34dt05_slot_get);

static mp_obj_t im34dt05_set_volume(mp_obj_t volume_in) {
    mp_int_t volume = mp_obj_get_int(volume_in);
    if (volume < 0 || volume > IM34DT05_VOLUME_MAX) {
        mp_raise_ValueError(MP_ERROR_TEXT("volume"));
    }
    im34dt05_volume = (uint8_t)volume;
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        // A new volume drops the level window in progress: the next window
        // holds samples of one gain only, and the last one keeps its own.
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        (void)im34dt05_stream_set_volume(o->stream, (uint8_t)volume);
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(im34dt05_set_volume_obj, im34dt05_set_volume);

static mp_obj_t im34dt05_volume_get(void) {
    return MP_OBJ_NEW_SMALL_INT(im34dt05_volume);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_volume_obj, im34dt05_volume_get);

static mp_obj_t im34dt05_set_window(mp_obj_t samples_in) {
    mp_int_t samples = mp_obj_get_int(samples_in);
    if (samples < IM34DT05_LEVEL_WINDOW_MIN || samples > IM34DT05_LEVEL_WINDOW_MAX) {
        mp_raise_ValueError(MP_ERROR_TEXT("window"));
    }
    im34dt05_window = (uint32_t)samples;
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        im34dt05_level_set_window(&o->stream->level, (uint32_t)samples);
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(im34dt05_set_window_obj, im34dt05_set_window);

// --- Level and samples -------------------------------------------------------

// (mean_square, peak, seq, volume) of the last completed window: `volume`
// is the one its samples were filtered at, which the dB SPL must use.
// (0.0, 0, 0, volume()) before the first window and without a stream.
static mp_obj_t im34dt05_level(void) {
    float mean_square = 0.0f;
    uint16_t peak = 0;
    uint32_t seq = 0;
    uint8_t volume = im34dt05_volume;
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        im34dt05_level_t copy = o->stream->level;
        MICROPY_END_ATOMIC_SECTION(state);
        seq = im34dt05_level_read(&copy, &mean_square, &peak);
        if (seq != 0) {
            volume = copy.volume;
        }
    }
    mp_obj_t items[4] = {
        mp_obj_new_float(mean_square),
        MP_OBJ_NEW_SMALL_INT(peak),
        mp_obj_new_int_from_uint(seq),
        MP_OBJ_NEW_SMALL_INT(volume),
    };
    return mp_obj_new_tuple(4, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_level_obj, im34dt05_level);

static mp_obj_t im34dt05_available(void) {
    im34dt05_obj_t* o = im34dt05_get();
    size_t n = 0;
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        n = im34dt05_ring_available(o->stream);
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return MP_OBJ_NEW_SMALL_INT(n);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_available_obj, im34dt05_available);

static mp_obj_t im34dt05_clear(void) {
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        im34dt05_ring_clear(o->stream);
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_clear_obj, im34dt05_clear);

static mp_obj_t im34dt05_overruns(void) {
    im34dt05_obj_t* o = im34dt05_get();
    return mp_obj_new_int_from_uint(o != NULL ? o->stream->overruns : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_overruns_obj, im34dt05_overruns);

static mp_obj_t im34dt05_dropped(void) {
    im34dt05_obj_t* o = im34dt05_get();
    return mp_obj_new_int_from_uint(o != NULL ? o->stream->dropped : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_dropped_obj, im34dt05_dropped);

// Copy up to `n` waiting samples (IRQ masked: one producer, one consumer).
static size_t im34dt05_read(im34dt05_obj_t* o, int16_t* dst, size_t n) {
    mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    size_t got = im34dt05_ring_read(o->stream, dst, n);
    MICROPY_END_ATOMIC_SECTION(state);
    return got;
}

// Fill dst with `n` samples, waiting for them; returns how many came
// before the stream stopped or the timeout.
static size_t im34dt05_read_blocking(im34dt05_obj_t* o, int16_t* dst, size_t n) {
    uint32_t timeout = (uint32_t)(n / IM34DT05_SAMPLES_PER_MS) + IM34DT05_READ_MARGIN_MS;
    uint32_t start = mp_hal_ticks_ms();
    size_t got = 0;
    for (;;) {
        got += im34dt05_read(o, dst + got, n - got);
        if (got == n || mp_hal_ticks_ms() - start > timeout) {
            return got;
        }
        mp_event_wait_ms(1);
        if (im34dt05_live() != o) {
            return got;  // stopped meanwhile (scheduler)
        }
    }
}

// The buffer of an array('h') (or a memoryview of one), as int16 samples.
static int16_t* im34dt05_samples_of(mp_obj_t buf_in, size_t* count, mp_uint_t flags) {
    mp_buffer_info_t info;
    mp_get_buffer_raise(buf_in, &info, flags);
    if (info.typecode != 'h') {
        mp_raise_TypeError(MP_ERROR_TEXT("buffer must be array('h')"));
    }
    *count = info.len / sizeof(int16_t);
    return (int16_t*)info.buf;
}

static mp_obj_t im34dt05_readinto(size_t n_args, const mp_obj_t* args) {
    size_t n;
    int16_t* dst = im34dt05_samples_of(args[0], &n, MP_BUFFER_WRITE);
    bool block = n_args > 1 && mp_obj_is_true(args[1]);
    im34dt05_obj_t* o = im34dt05_get();
    size_t got = 0;
    if (o != NULL) {
        got = (block && o->running) ? im34dt05_read_blocking(o, dst, n) : im34dt05_read(o, dst, n);
    }
    return MP_OBJ_NEW_SMALL_INT(got);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(im34dt05_readinto_obj, 1, 2, im34dt05_readinto);

// --- Frequency ---------------------------------------------------------------

static mp_obj_t im34dt05_pair(float a, float b) {
    mp_obj_t items[2] = {mp_obj_new_float(a), mp_obj_new_float(b)};
    return mp_obj_new_tuple(2, items);
}

// The FFT arrays go on the C stack, as in the Arduino driver: with the
// Screen running, the heap may hold no free 4 KB block at all, even after
// a collect (issue #565). They go on the heap, as before, only when the
// call is made with too little C stack left.

#if MICROPY_STACK_CHECK
// C stack kept free below the arrays (IM34DT05_FFT_STACK_MARGIN, 3 KB)
// before stack_limit, which itself stops MICROPY_STACK_CHECK_MARGIN (1 KB
// on stm32) short of the end of the 16 KB stack: 4 KB in all stay below
// the arrays. While frequency() waits 32 ms for its samples, then runs the
// FFT, they hold:
// - the call itself: the saved registers of the frame of the arrays,
//   im34dt05_read_blocking(), mp_event_wait_ms(), mp_handle_pending() and
//   im34dt05_fft_dominant(), about 170 bytes (gcc -fstack-usage);
// - the scheduled tasks that mp_handle_pending() runs there: the NimBLE
//   host (this port runs all BLE events in the scheduler; its largest frames
//   are under 300 bytes, its deepest chain, pairing crypto, an estimated
//   2 KB at most) and the Python callbacks, which MicroPython stops with
//   RuntimeError at stack_limit instead of overflowing;
// - the interrupt handlers, on the same stack (no RTOS). The DMA interrupt
//   of the microphone takes at most: 104 bytes for the exception
//   frame with the FPU context, then im34dt05_isr_half() 24,
//   im34dt05_isr_block() 96, im34dt05_isr_filter_process() 64 and
//   im34dt05_isr_fir() 152 (gcc -fstack-usage, -Os, Cortex-M4; the HAL
//   handler and im34dt05_isr_dma_half() end in tail calls), 440 in all. The
//   work array of the filter (394 bytes) lives in the stream, not on this
//   stack: on the stack, it brought the interrupt to about 830 bytes. Within
//   the 1 KB of MICROPY_STACK_CHECK_MARGIN, that leaves about 580 bytes for
//   the C frames that run past the last stack check (mp_execute_bytecode()
//   and the calls around it, up to about 280 bytes) and for raising its
//   RuntimeError (110 to 220 bytes).
// The (hz, mean_square) objects are made after the frame of the arrays is
// gone. A normal call takes the stack path: it needs 8 KB free (5 KB of
// arrays + 3 KB of margin), i.e. a caller depth (micropython.stack_use())
// under about 7 KB of the 15 KB before stack_limit.

// True when `bytes` of arrays and the margin fit before stack_limit
// (im34dt05_fft_stack_fits(), tested on the host). Each thread has its own
// stack_top and stack_limit (py/modthread.c).
static bool im34dt05_stack_fits(size_t bytes) {
    return im34dt05_fft_stack_fits(mp_cstack_usage(), MP_STATE_THREAD(stack_limit), bytes);
}
#endif

// (hz, mean_square) of IM34DT05_FFT_SIZE new samples read into `samples`,
// with the FFT in `work`: drops the waiting samples, waits for new ones
// (32 ms), then runs the FFT. The same code for both places of the arrays.
static float im34dt05_frequency_with(im34dt05_obj_t* o, int16_t* samples, float* work,
                                     float* mean_square) {
    im34dt05_clear();
    float hz = NAN;
    *mean_square = NAN;
    if (im34dt05_read_blocking(o, samples, IM34DT05_FFT_SIZE) == IM34DT05_FFT_SIZE) {
        hz = im34dt05_fft_dominant(samples, IM34DT05_FFT_SIZE, (float)IM34DT05_SAMPLE_RATE, work,
                                   mean_square);
    }
    return hz;
}

#if MICROPY_STACK_CHECK
// The arrays in a frame of their own (never inlined): only the stack path
// takes the 5 KB.
static MP_NOINLINE float im34dt05_frequency_on_stack(im34dt05_obj_t* o, float* mean_square) {
    int16_t samples[IM34DT05_FFT_SIZE];
    float work[IM34DT05_FFT_WORK];
    return im34dt05_frequency_with(o, samples, work, mean_square);
}
#endif

// The arrays on the heap (1 KB of samples and 4 KB of floats, freed before
// returning); MemoryError when they do not fit.
static float im34dt05_frequency_on_heap(im34dt05_obj_t* o, float* mean_square) {
    int16_t* samples = m_new(int16_t, IM34DT05_FFT_SIZE);
    float* work = m_new(float, IM34DT05_FFT_WORK);
    float hz = im34dt05_frequency_with(o, samples, work, mean_square);
    m_del(float, work, IM34DT05_FFT_WORK);
    m_del(int16_t, samples, IM34DT05_FFT_SIZE);
    return hz;
}

// (hz, mean_square) of IM34DT05_FFT_SIZE new samples, the arrays on the C
// stack, or on the heap when too little stack is left.
static mp_obj_t im34dt05_frequency(void) {
    im34dt05_obj_t* o = im34dt05_live();
    if (o == NULL) {
        return im34dt05_pair(NAN, NAN);
    }
    float hz;
    float mean_square;
#if MICROPY_STACK_CHECK
    if (im34dt05_stack_fits(IM34DT05_FFT_SAMPLES_BYTES + IM34DT05_FFT_WORK_BYTES)) {
        hz = im34dt05_frequency_on_stack(o, &mean_square);
    } else
#endif
    {
        hz = im34dt05_frequency_on_heap(o, &mean_square);
    }
    return im34dt05_pair(hz, mean_square);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_frequency_obj, im34dt05_frequency);

// --- Diagnostics (firmware built with IM34DT05_DIAG=1) -----------------------

#ifdef IM34DT05_DIAG

#if MICROPY_STACK_CHECK
// The work array in a frame of its own, as for frequency().
static MP_NOINLINE float im34dt05_dominant_on_stack(const int16_t* samples, size_t n, float fs) {
    float work[IM34DT05_FFT_WORK];
    return im34dt05_fft_dominant(samples, n, fs, work, NULL);
}
#endif

// Dominant frequency of an array('h'): the 4 KB work array on the C stack,
// or on the heap when too little stack is left (MemoryError when it does
// not fit there).
static mp_obj_t im34dt05_dominant(size_t n_args, const mp_obj_t* args) {
    size_t n;
    const int16_t* samples = im34dt05_samples_of(args[0], &n, MP_BUFFER_READ);
    float fs = n_args > 1 ? mp_obj_get_float(args[1]) : (float)IM34DT05_SAMPLE_RATE;
    if (!(fs > 0.0f)) {
        mp_raise_ValueError(MP_ERROR_TEXT("fs"));
    }
    float hz;
#if MICROPY_STACK_CHECK
    if (im34dt05_stack_fits(IM34DT05_FFT_WORK_BYTES)) {
        hz = im34dt05_dominant_on_stack(samples, n, fs);
    } else
#endif
    {
        float* work = m_new(float, IM34DT05_FFT_WORK);
        hz = im34dt05_fft_dominant(samples, n, fs, work, NULL);
        m_del(float, work, IM34DT05_FFT_WORK);
    }
    return mp_obj_new_float(hz);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(im34dt05_dominant_obj, 1, 2, im34dt05_dominant);

static mp_obj_t im34dt05_stats(void) {
    uint32_t blocks = 0;
    uint64_t cycles = 0;
    uint32_t max = 0;
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        blocks = o->stat_blocks;
        cycles = o->stat_cycles;
        max = o->stat_max;
        MICROPY_END_ATOMIC_SECTION(state);
    }
    mp_obj_t items[3] = {
        mp_obj_new_int_from_uint(blocks),
        mp_obj_new_int_from_uint(blocks == 0 ? 0 : (uint32_t)(cycles / blocks)),
        mp_obj_new_int_from_uint(max),
    };
    return mp_obj_new_tuple(3, items);
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_stats_obj, im34dt05_stats);

static mp_obj_t im34dt05_reset_stats(void) {
    im34dt05_obj_t* o = im34dt05_get();
    if (o != NULL) {
        mp_uint_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        o->stat_blocks = 0;
        o->stat_cycles = 0;
        o->stat_max = 0;
        MICROPY_END_ATOMIC_SECTION(state);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_reset_stats_obj, im34dt05_reset_stats);

#endif  // IM34DT05_DIAG

// --- Object and module -------------------------------------------------------

// Finaliser: a soft reset sweeps the heap and calls it before the heap is
// reused, so the DMA never writes into a freed buffer.
static mp_obj_t im34dt05_obj_del(mp_obj_t self_in) {
    im34dt05_release(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(im34dt05_obj_del_obj, im34dt05_obj_del);

static const mp_rom_map_elem_t im34dt05_obj_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&im34dt05_obj_del_obj)},
};
static MP_DEFINE_CONST_DICT(im34dt05_obj_locals, im34dt05_obj_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(im34dt05_type, MP_QSTR__im34dt05, MP_TYPE_FLAG_NONE, locals_dict,
                                &im34dt05_obj_locals);

// Called at the first import after each boot or soft reset: the root
// pointer still holds the address of the object of the previous session,
// already finalised, and the settings their last values.
static mp_obj_t im34dt05_init(void) {
    MP_STATE_PORT(im34dt05_obj) = NULL;
    im34dt05_volume = IM34DT05_VOLUME_DEFAULT;
    im34dt05_window = IM34DT05_LEVEL_WINDOW_DEFAULT;
    im34dt05_slot_mode = IM34DT05_SLOT_AUTO;
    im34dt05_slot = 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(im34dt05_init_obj, im34dt05_init);

static const mp_rom_map_elem_t im34dt05_module_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__im34dt05)},
    {MP_ROM_QSTR(MP_QSTR___init__), MP_ROM_PTR(&im34dt05_init_obj)},
    {MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&im34dt05_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&im34dt05_stop_obj)},
    {MP_ROM_QSTR(MP_QSTR_power), MP_ROM_PTR(&im34dt05_power_obj)},
    {MP_ROM_QSTR(MP_QSTR_running), MP_ROM_PTR(&im34dt05_running_obj)},
    {MP_ROM_QSTR(MP_QSTR_alive), MP_ROM_PTR(&im34dt05_alive_obj)},
    {MP_ROM_QSTR(MP_QSTR_set_slot), MP_ROM_PTR(&im34dt05_set_slot_obj)},
    {MP_ROM_QSTR(MP_QSTR_slot), MP_ROM_PTR(&im34dt05_slot_obj)},
    {MP_ROM_QSTR(MP_QSTR_set_volume), MP_ROM_PTR(&im34dt05_set_volume_obj)},
    {MP_ROM_QSTR(MP_QSTR_volume), MP_ROM_PTR(&im34dt05_volume_obj)},
    {MP_ROM_QSTR(MP_QSTR_set_window), MP_ROM_PTR(&im34dt05_set_window_obj)},
    {MP_ROM_QSTR(MP_QSTR_level), MP_ROM_PTR(&im34dt05_level_obj)},
    {MP_ROM_QSTR(MP_QSTR_available), MP_ROM_PTR(&im34dt05_available_obj)},
    {MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&im34dt05_clear_obj)},
    {MP_ROM_QSTR(MP_QSTR_overruns), MP_ROM_PTR(&im34dt05_overruns_obj)},
    {MP_ROM_QSTR(MP_QSTR_dropped), MP_ROM_PTR(&im34dt05_dropped_obj)},
    {MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&im34dt05_readinto_obj)},
    {MP_ROM_QSTR(MP_QSTR_frequency), MP_ROM_PTR(&im34dt05_frequency_obj)},
#ifdef IM34DT05_DIAG
    {MP_ROM_QSTR(MP_QSTR_dominant), MP_ROM_PTR(&im34dt05_dominant_obj)},
    {MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&im34dt05_stats_obj)},
    {MP_ROM_QSTR(MP_QSTR_reset_stats), MP_ROM_PTR(&im34dt05_reset_stats_obj)},
#endif
};
static MP_DEFINE_CONST_DICT(im34dt05_module_globals, im34dt05_module_globals_table);

const mp_obj_module_t im34dt05_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t*)&im34dt05_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR__im34dt05, im34dt05_module);
