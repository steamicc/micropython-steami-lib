// SPDX-License-Identifier: GPL-3.0-or-later
//
// Block pipeline of the STeaMi IMP34DT05 module, run by the DMA interrupt:
// the steps of the Arduino driver's processBlock() (arduino-steami-lib,
// SteamiIMP34DT05.cpp): warm-up, slot detection, settling, filter, ring
// of samples and sound level; plus the detection of lost DMA rounds.
//
// Every function reached from the interrupt is named im34dt05_isr_*: the
// firmware links those into RAM, so that the acquisition goes on while
// the flash is erased or programmed. They call nothing in flash and read
// no const table. Pure C, builds on the host: the tests feed it frames.
//
// The other functions run outside the interrupt; when the stream runs,
// they are called with the interrupt masked (or on an atomic copy).

#ifndef IM34DT05_ISR_H
#define IM34DT05_ISR_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "im34dt05_filter.h"
#include "im34dt05_level.h"

// SAI frames: one byte per slot, two slots alternating.
#define IM34DT05_SAI_SLOTS 2
// One 1 ms block of SAI frames (2 slots x 160 PDM bytes).
#define IM34DT05_SAI_BYTES_PER_BLOCK (IM34DT05_SAI_SLOTS * IM34DT05_PDM_BYTES_PER_BLOCK)
// PCM samples per block.
#define IM34DT05_SAMPLES_PER_BLOCK (IM34DT05_PDM_BYTES_PER_BLOCK / IM34DT05_PDM_BYTES_PER_SAMPLE)
// Blocks per DMA half-buffer (4 ms).
#define IM34DT05_BLOCKS_PER_HALF 4

// Slot mode: automatic detection, or a fixed slot (0 or 1).
#define IM34DT05_SLOT_AUTO 0xFF
// im34dt05_stream_slot() when the detection found no live slot.
#define IM34DT05_DETECT_NONE (-1)

// Blocks dropped after a start. The microphone answers after 10 ms, but its
// output begins far from its rest value and takes about 130 ms to come back
// to it, whatever the board: before that, the level reads up to 12 dB too high.
// With a known slot, the first sample comes after these blocks and
// IM34DT05_SETTLE_BLOCKS: 130 ms.
#define IM34DT05_WARMUP_BLOCKS 100
// Blocks of slot detection, the first ones only letting the filters settle.
#define IM34DT05_DETECT_BLOCKS 16
#define IM34DT05_DETECT_SETTLE_BLOCKS 8
// Volume of the two detection filters (gain 2).
#define IM34DT05_DETECT_VOLUME 1
// Blocks filtered but not delivered after a start, a slot change or a loss,
// while the high-pass filter (3 ms) forgets the DC offset of the microphone.
// The offset is some hundred times the noise of a quiet room: after 10 ms,
// what is left is still heard.
#define IM34DT05_SETTLE_BLOCKS 30
// The stream is alive while a block arrived within this delay.
#define IM34DT05_ALIVE_MS 50

// Samples of the ring (64 ms). A power of two.
#define IM34DT05_RING_SAMPLES 1024

typedef struct im34dt05_stream {
    // Filter of the microphone's slot, and one per slot for the detection.
    im34dt05_filter_t filter;
    im34dt05_filter_t detect[IM34DT05_SAI_SLOTS];
    im34dt05_level_t level;

    // Work array of im34dt05_isr_filter_process(), here rather than on the
    // stack of the DMA interrupt (394 bytes): the interrupt is its only
    // user, and it filters one slot at a time.
    int16_t work[IM34DT05_FILTER_WORK] __attribute__((aligned(4)));

    // Ring of samples: one producer (the interrupt), one consumer.
    int16_t ring[IM34DT05_RING_SAMPLES];
    uint32_t head;
    uint32_t tail;

    // Blocks received since the start, samples lost because the ring was
    // full, DMA half-buffers lost (late interrupt).
    uint32_t blocks;
    uint32_t overruns;
    uint32_t dropped;

    // Slot detection: live bytes and filtered energy of each slot.
    uint32_t slot_score[IM34DT05_SAI_SLOTS];
    uint64_t slot_energy[IM34DT05_SAI_SLOTS];

    // IM34DT05_SLOT_AUTO or the forced slot; slot in use; whether it is
    // known; whether the next start must detect it again; whether the
    // detection found a live slot.
    uint8_t slot_mode;
    uint8_t slot;
    bool slot_locked;
    bool redetect;
    bool slot_live;

    // Blocks still to filter without delivering them.
    uint16_t settle;

    // Tick (ms) of the last block and of the last half-buffer; whether a
    // half-buffer arrived since the start.
    uint32_t last_block_ms;
    uint32_t last_half_ms;
    bool half_seen;
} im34dt05_stream_t;

// Reset the stream for a start: empty ring, counters at 0, level at
// `seq` 0 with the default window, filters cleared, main filter at
// `volume` (0..6). `slot_mode` IM34DT05_SLOT_AUTO detects the slot (146
// blocks before the first sample); 0 or 1 uses that slot (130 blocks): a
// restart that keeps a detected slot passes it. `now_ms` is the tick.
void im34dt05_stream_init(im34dt05_stream_t* s, const im34dt05_tables_t* t, uint8_t volume,
                          uint8_t slot_mode, uint32_t now_ms);

// Process one block of SAI frames (IM34DT05_SAI_BYTES_PER_BLOCK bytes,
// slot 0 first) received at tick `now_ms`.
void im34dt05_isr_block(im34dt05_stream_t* s, const uint8_t* frame, uint32_t now_ms);

// Process one DMA half-buffer (IM34DT05_BLOCKS_PER_HALF blocks) received
// at tick `now_ms`. `both_flags` tells that the half-transfer and the
// transfer-complete flags were both pending at the interrupt entry. A
// lost half-buffer is counted in `dropped`; the stream then restarts its
// main filter and settling, and drops the level window in progress.
void im34dt05_isr_half(im34dt05_stream_t* s, const uint8_t* half, uint32_t now_ms, bool both_flags);

// True once the slot is known and the filters settled: samples flow.
bool im34dt05_stream_ready(const im34dt05_stream_t* s);

// Slot in use (0 or 1), or IM34DT05_DETECT_NONE when the detection found
// a flat data line on both slots (no microphone answers).
int im34dt05_stream_slot(const im34dt05_stream_t* s);

// True when a block arrived within IM34DT05_ALIVE_MS of `now_ms`.
bool im34dt05_stream_alive(const im34dt05_stream_t* s, uint32_t now_ms);

// Set the volume (0..6) of the main filter now. A new volume drops the
// level window in progress (no window mixes two gains); the last
// completed window keeps the volume it was measured at. Returns false,
// and changes nothing, above IM34DT05_VOLUME_MAX.
bool im34dt05_stream_set_volume(im34dt05_stream_t* s, uint8_t volume);

// 0 or 1: use that slot now; if it changes, the main filter restarts,
// IM34DT05_SETTLE_BLOCKS blocks are dropped and so is the level window in
// progress (no window mixes two slots). IM34DT05_SLOT_AUTO: detect
// again at the next start, keep the current slot meanwhile. Returns false
// for any other value.
bool im34dt05_stream_set_slot(im34dt05_stream_t* s, uint8_t slot);

// Copy up to `n` samples, oldest first, and free them; return the count.
size_t im34dt05_ring_read(im34dt05_stream_t* s, int16_t* dst, size_t n);
// Samples waiting in the ring.
size_t im34dt05_ring_available(const im34dt05_stream_t* s);
// Drop the samples waiting in the ring.
void im34dt05_ring_clear(im34dt05_stream_t* s);

#endif  // IM34DT05_ISR_H
