// SPDX-License-Identifier: GPL-3.0-or-later
//
// Block pipeline of the STeaMi IMP34DT05 module. Ported from the Arduino
// driver (arduino-steami-lib, lib/im34dt05/src/SteamiIMP34DT05.cpp,
// lines 205-329: processBlock(), detectSlot(), publish(); setSlot() and
// the ring functions), with the same constants, so that the samples and
// the level are bit-identical. Added: the detection of lost DMA
// half-buffers, which the Arduino driver does not need.

#include "im34dt05_isr.h"

#define IM34DT05_RING_MASK (IM34DT05_RING_SAMPLES - 1)

#if (IM34DT05_RING_SAMPLES & IM34DT05_RING_MASK) != 0
#error "IM34DT05_RING_SAMPLES must be a power of two"
#endif

// A half-buffer lasts 4 ms. An interrupt late by less than 4 ms still
// finds its half intact (the DMA is writing the other one), and the tick
// is +/-1 ms: a gap of 5 to 9 ms between two half-buffers is not a loss.
#define IM34DT05_HALF_MS 4
#define IM34DT05_LOSS_MIN_MS 10

// --- Outside the interrupt ---------------------------------------------------

void im34dt05_stream_init(im34dt05_stream_t* s, const im34dt05_tables_t* t, uint8_t volume,
                          uint8_t slot_mode, uint32_t now_ms) {
    im34dt05_filter_init(&s->filter, t, volume);
    for (int i = 0; i < IM34DT05_SAI_SLOTS; i++) {
        im34dt05_filter_init(&s->detect[i], t, IM34DT05_DETECT_VOLUME);
        s->slot_score[i] = 0;
        s->slot_energy[i] = 0;
    }
    im34dt05_level_init(&s->level);
    im34dt05_level_set_volume(&s->level, s->filter.volume);
    s->head = 0;
    s->tail = 0;
    s->blocks = 0;
    s->overruns = 0;
    s->dropped = 0;
    s->settle = IM34DT05_SETTLE_BLOCKS;
    s->redetect = false;
    if (slot_mode < IM34DT05_SAI_SLOTS) {
        s->slot_mode = slot_mode;
        s->slot = slot_mode;
        s->slot_locked = true;
    } else {
        s->slot_mode = IM34DT05_SLOT_AUTO;
        s->slot = 0;
        s->slot_locked = false;
    }
    s->slot_live = true;  // forced slot: nothing to check against
    s->last_block_ms = now_ms;
    s->last_half_ms = now_ms;
    s->half_seen = false;
}

bool im34dt05_stream_ready(const im34dt05_stream_t* s) {
    return s->slot_locked && s->blocks > IM34DT05_WARMUP_BLOCKS && s->settle == 0;
}

int im34dt05_stream_slot(const im34dt05_stream_t* s) {
    return s->slot_live ? (int)s->slot : IM34DT05_DETECT_NONE;
}

bool im34dt05_stream_alive(const im34dt05_stream_t* s, uint32_t now_ms) {
    return now_ms - s->last_block_ms <= IM34DT05_ALIVE_MS;
}

bool im34dt05_stream_set_volume(im34dt05_stream_t* s, uint8_t volume) {
    if (!im34dt05_filter_set_volume(&s->filter, volume)) {
        return false;
    }
    im34dt05_level_set_volume(&s->level, volume);
    return true;
}

bool im34dt05_stream_set_slot(im34dt05_stream_t* s, uint8_t slot) {
    if (slot == IM34DT05_SLOT_AUTO) {
        s->slot_mode = IM34DT05_SLOT_AUTO;
        s->redetect = true;  // keep the current slot until the next start
        return true;
    }
    if (slot >= IM34DT05_SAI_SLOTS) {
        return false;
    }
    s->slot_mode = slot;
    s->redetect = false;
    if (s->slot != slot || !s->slot_locked) {
        s->slot = slot;
        im34dt05_isr_filter_reset(&s->filter);
        s->settle = IM34DT05_SETTLE_BLOCKS;
        im34dt05_isr_level_abandon(&s->level);
    }
    s->slot_locked = true;
    s->slot_live = true;
    return true;
}

size_t im34dt05_ring_available(const im34dt05_stream_t* s) {
    return s->head - s->tail;
}

size_t im34dt05_ring_read(im34dt05_stream_t* s, int16_t* dst, size_t n) {
    uint32_t tail = s->tail;
    size_t waiting = s->head - tail;
    if (n > waiting) {
        n = waiting;
    }
    for (size_t i = 0; i < n; i++) {
        dst[i] = s->ring[(tail + i) & IM34DT05_RING_MASK];
    }
    s->tail = tail + (uint32_t)n;
    return n;
}

void im34dt05_ring_clear(im34dt05_stream_t* s) {
    s->tail = s->head;
}

// --- Interrupt path ----------------------------------------------------------

// A PDM byte equal to 0x00 or 0xFF means eight identical bits in a row:
// what a data line nobody drives gives. A live microphone, even in
// silence, toggles its output all the time.
static inline __attribute__((always_inline)) bool im34dt05_isr_live_byte(uint8_t value) {
    return value != 0x00 && value != 0xFF;
}

// Store delivered samples; a sample that finds the ring full is lost and
// counted in `overruns`.
static void im34dt05_isr_ring_push(im34dt05_stream_t* s, const int16_t* pcm, size_t n) {
    uint32_t head = s->head;
    const uint32_t tail = s->tail;  // the reader only frees space meanwhile
    uint32_t overruns = s->overruns;
    for (size_t i = 0; i < n; i++) {
        if (head - tail >= IM34DT05_RING_SAMPLES) {
            overruns++;
        } else {
            s->ring[head & IM34DT05_RING_MASK] = pcm[i];
            head++;
        }
    }
    s->head = head;
    s->overruns = overruns;
}

// The SAI samples D1 on both clock edges: one slot carries the
// microphone, the other reads the line while the microphone leaves it
// undriven (PA10 has no pull resistor). That line holds the last bit,
// drifts (long runs of 0 or 1) or picks up the clock (a random bit
// stream). A random stream toggles as much as a real one, but once
// filtered it is far louder than a microphone in a room. Hence: keep the
// slots whose bytes toggle, then pick the quietest one.
static void im34dt05_isr_detect(im34dt05_stream_t* s, const uint8_t* frame, uint32_t detect_block) {
    bool measure = detect_block > IM34DT05_DETECT_SETTLE_BLOCKS;
    for (int slot = 0; slot < IM34DT05_SAI_SLOTS; slot++) {
        uint32_t live = 0;
        for (size_t i = 0; i < IM34DT05_PDM_BYTES_PER_BLOCK; i++) {
            if (im34dt05_isr_live_byte(frame[i * IM34DT05_SAI_SLOTS + slot])) {
                live++;
            }
        }
        s->slot_score[slot] += live;

        int16_t pcm[IM34DT05_SAMPLES_PER_BLOCK + 1];
        size_t count = im34dt05_isr_filter_process(&s->detect[slot], frame + slot,
                                                   IM34DT05_PDM_BYTES_PER_BLOCK,
                                                   IM34DT05_SAI_SLOTS, pcm, s->work);
        uint64_t energy = 0;
        for (size_t i = 0; i < count; i++) {
            int32_t value = pcm[i];
            energy += (uint64_t)(value * value);
        }
        if (measure) {
            s->slot_energy[slot] += energy;
        }
    }
    if (detect_block < IM34DT05_DETECT_BLOCKS) {
        return;
    }

    // Alive when at least a quarter of the bytes toggle.
    uint32_t needed = (uint32_t)IM34DT05_DETECT_BLOCKS * IM34DT05_PDM_BYTES_PER_BLOCK / 4;
    bool live0 = s->slot_score[0] >= needed;
    bool live1 = s->slot_score[1] >= needed;
    uint8_t best = 0;
    if (live0 && live1) {
        best = (s->slot_energy[1] < s->slot_energy[0]) ? 1 : 0;
    } else if (live1) {
        best = 1;
    }
    s->slot_live = live0 || live1;
    s->slot = best;
    im34dt05_isr_filter_reset(&s->filter);
    s->settle = IM34DT05_SETTLE_BLOCKS;
    s->slot_locked = true;
}

void im34dt05_isr_block(im34dt05_stream_t* s, const uint8_t* frame, uint32_t now_ms) {
    s->last_block_ms = now_ms;
    uint32_t block = s->blocks + 1;
    s->blocks = block;
    if (block <= IM34DT05_WARMUP_BLOCKS) {
        return;  // the microphone is waking up
    }
    if (!s->slot_locked) {
        im34dt05_isr_detect(s, frame, block - IM34DT05_WARMUP_BLOCKS);
        return;
    }

    int16_t pcm[IM34DT05_SAMPLES_PER_BLOCK + 1];
    size_t count = im34dt05_isr_filter_process(&s->filter, frame + s->slot,
                                               IM34DT05_PDM_BYTES_PER_BLOCK, IM34DT05_SAI_SLOTS,
                                               pcm, s->work);
    if (s->settle > 0) {
        s->settle = s->settle - 1;  // filtered, not delivered
        return;
    }
    im34dt05_isr_ring_push(s, pcm, count);
    im34dt05_isr_level_add(&s->level, pcm, count);
}

void im34dt05_isr_half(im34dt05_stream_t* s, const uint8_t* half, uint32_t now_ms,
                       bool both_flags) {
    if (s->half_seen) {
        // A late interrupt that finds the other flag pending lost one
        // half-buffer; the time only adds the case of several rounds,
        // which the flags cannot count.
        uint32_t delta = now_ms - s->last_half_ms;
        uint32_t missed = 0;
        if (delta >= IM34DT05_LOSS_MIN_MS) {
            missed = (delta + IM34DT05_HALF_MS / 2) / IM34DT05_HALF_MS - 1;
        }
        if (both_flags && missed == 0) {
            missed = 1;
        }
        if (missed > 0) {
            // The PDM stream is discontinuous: restart the filter, drop
            // the settling blocks and the level window in progress.
            s->dropped += missed;
            im34dt05_isr_filter_reset(&s->filter);
            s->settle = IM34DT05_SETTLE_BLOCKS;
            im34dt05_isr_level_abandon(&s->level);
        }
    }
    s->half_seen = true;
    s->last_half_ms = now_ms;
    for (int b = 0; b < IM34DT05_BLOCKS_PER_HALF; b++) {
        im34dt05_isr_block(s, half + b * IM34DT05_SAI_BYTES_PER_BLOCK, now_ms);
    }
}
