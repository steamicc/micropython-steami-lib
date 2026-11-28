// SPDX-License-Identifier: BSD-3-Clause
//
// SAI1 PDM capture of the STeaMi IMP34DT05 module, for the STM32WB55 of
// the STeaMi board: PLLSAI1, SAI1 block A (PDM interface, by registers),
// and its circular DMA on DMA2_Channel1 (descriptor dma_SAI_1_A_RX of the
// firmware). See im34dt05_sai.c for the origin and the licence.

#ifndef IM34DT05_SAI_H
#define IM34DT05_SAI_H

#include <stdbool.h>
#include <stdint.h>

// The HAL types first: dma.h uses DMA_HandleTypeDef.
#include "py/mphal.h"
#include "py/obj.h"

#include "dma.h"
#include "im34dt05_filter.h"
#include "im34dt05_isr.h"

// Circular DMA buffer: two halves of IM34DT05_BLOCKS_PER_HALF blocks of
// SAI frames (2 x 4 x 320 = 2 560 bytes); each interrupt hands one half,
// 4 ms of sound, to im34dt05_isr_half().
#define IM34DT05_DMA_HALF_BYTES (IM34DT05_BLOCKS_PER_HALF * IM34DT05_SAI_BYTES_PER_BLOCK)
#define IM34DT05_DMA_BYTES (2 * IM34DT05_DMA_HALF_BYTES)

// The microphone object: one per board, held by a root pointer while the
// buffers exist. Allocated on the heap with a finaliser; the interrupt
// reaches it through dma.Parent.
typedef struct _im34dt05_obj_t {
    mp_obj_base_t base;
    DMA_HandleTypeDef dma;
    uint8_t* dma_buf;
    im34dt05_tables_t* tables;
    im34dt05_stream_t* stream;
    // dma_init() done (channel reserved, NVIC on); channel started; PLLSAI1,
    // SAI1 and its pins set up; samples flowing (between start() or
    // power(True) and stop() or power(False)).
    bool dma_ready;
    bool dma_on;
    bool sai_on;
    bool running;
#ifdef IM34DT05_DIAG
    // Conversion cost (DWT cycles), per 1 ms block.
    uint32_t stat_blocks;
    uint64_t stat_cycles;
    uint32_t stat_max;
#endif
} im34dt05_obj_t;

// Start PLLSAI1 (64 MHz), SAI1 block A and its DMA into o->dma_buf; the
// interrupt then feeds o->stream, which must be initialised. Calls
// dma_init() only the first time for `o`. Returns false when the clock
// does not start or the DMA channel is busy (call im34dt05_sai_stop()).
bool im34dt05_sai_start(im34dt05_obj_t* o);

// Ordered stop: SAIEN off and read back 0, DMAEN off, DMA channel off,
// dma_deinit(), then SAI1 clock and PLLSAI1 off. Safe on a partial start.
void im34dt05_sai_stop(im34dt05_obj_t* o);

// Same as im34dt05_sai_stop() but keeps dma_init() (power(False)): the
// next im34dt05_sai_start() restarts the same channel.
void im34dt05_sai_sleep(im34dt05_obj_t* o);

// True when PLLSAI1 is locked at N = 16, P = 2 with its P output on, and
// SAI1 takes its clock from it (reads RCC->CR, PLLSAI1CFGR and CCIPR).
bool im34dt05_sai_clock_ok(void);

// DMA callbacks (interrupt path, linked into RAM): half-transfer and
// transfer-complete hand the first and the second half of the buffer.
void im34dt05_isr_dma_half(DMA_HandleTypeDef* h);
void im34dt05_isr_dma_full(DMA_HandleTypeDef* h);

#endif  // IM34DT05_SAI_H
