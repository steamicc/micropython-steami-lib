// SPDX-License-Identifier: BSD-3-Clause
//
// SAI1 PDM capture of the STeaMi IMP34DT05 module.
//
// Ported from the Arduino driver (arduino-steami-lib,
// lib/im34dt05/src/SteamiPdmSai.cpp), itself adapted from
// STMicroelectronics' X-NUCLEO-IKS02A1-Audio library, version 1.1.1
// (https://github.com/stm32duino/X-NUCLEO-IKS02A1-Audio), file
// pdm_low_level_l476rg.cpp: SAI master receiver feeding a circular DMA
// buffer, each half handed over from the half-transfer and
// transfer-complete interrupts.
//
// Changes for MicroPython (STeaMi contributors, same licence):
// - the SAI is programmed by its registers, with the values HAL_SAI_Init()
//   writes for the Arduino settings: the firmware does not build HAL SAI;
// - DMA2_Channel1 through the firmware's dma_SAI_1_A_RX descriptor and
//   dma_init(), instead of DMA1_Channel1 (SPI1_RX of the screen there);
// - halves of 4 blocks (4 ms) instead of 1, with the loss detection of
//   im34dt05_isr_half();
// - the clock check reads the RCC registers instead of calling
//   HAL_RCCEx_GetPeriphCLKFreq(), which the firmware does not link;
// - the two DMA callbacks are on the interrupt path: the firmware links
//   every im34dt05_isr_* function into RAM.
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

#include "im34dt05_sai.h"

#include "py/mphal.h"
#include "stm32wbxx_ll_hsem.h"

// SAI1 kernel clock: PLLSAI1 "P" = 8 MHz x 16 / 2 = 64 MHz (the PLL input
// is HSE 32 MHz / 4, shared with the main PLL).
#define IM34DT05_PLLSAI1_N 16
// PLLSAI1CFGR.PLLP field for P = 2.
#define IM34DT05_PLLSAI1_P_FIELD 1
// Bit clock = 64 MHz / 25 = 2.56 MHz, two bits (one per slot) per period
// of MIC_CLK: 1.28 MHz.
#define IM34DT05_SAI_MCKDIV 25
// One 16-bit frame holds the two 8-bit slots of the microphone pair.
#define IM34DT05_SAI_FRAME_BITS 16

// Register reads before a stop step gives up (SAIEN and CCR.EN clear
// within a frame, about 6 us; this is several ms at 64 MHz). A stop also
// runs from the finaliser, so it does not wait on mp_event_wait_ms().
#define IM34DT05_STOP_SPINS 100000

// MIC_CLK = PA3 (SAI1_CK1), MIC_IN = PA10 (SAI1_D1), alternate function 3.
#define IM34DT05_PIN_CLK pin_A3
#define IM34DT05_PIN_DATA pin_A10

// --- Interrupt path (linked into RAM) ----------------------------------------

// Hand one half of the DMA buffer to the stream. `other_flag` is the
// flag of the other half: still pending means that the interrupt came
// so late that both halves completed (the HAL has cleared ours).
static inline __attribute__((always_inline)) void im34dt05_isr_dma_hand(DMA_HandleTypeDef* h,
                                                                        uint32_t offset,
                                                                        uint32_t other_flag) {
    im34dt05_obj_t* o = (im34dt05_obj_t*)h->Parent;
    bool both = (h->DmaBaseAddress->ISR & (other_flag << (h->ChannelIndex & 0x1cU))) != 0;
#ifdef IM34DT05_DIAG
    uint32_t start = DWT->CYCCNT;
#endif
    im34dt05_isr_half(o->stream, o->dma_buf + offset, uwTick, both);
#ifdef IM34DT05_DIAG
    uint32_t cycles = DWT->CYCCNT - start;
    uint32_t per_block = cycles / IM34DT05_BLOCKS_PER_HALF;
    o->stat_blocks += IM34DT05_BLOCKS_PER_HALF;
    o->stat_cycles += cycles;
    if (per_block > o->stat_max) {
        o->stat_max = per_block;
    }
#endif
}

void im34dt05_isr_dma_half(DMA_HandleTypeDef* h) {
    im34dt05_isr_dma_hand(h, 0, DMA_FLAG_TC1);
}

void im34dt05_isr_dma_full(DMA_HandleTypeDef* h) {
    im34dt05_isr_dma_hand(h, IM34DT05_DMA_HALF_BYTES, DMA_FLAG_HT1);
}

// --- Clock -------------------------------------------------------------------

bool im34dt05_sai_clock_ok(void) {
    uint32_t cfgr = RCC->PLLSAI1CFGR;
    return (RCC->CR & RCC_CR_PLLSAI1RDY) != 0 &&
           ((cfgr & RCC_PLLSAI1CFGR_PLLN) >> RCC_PLLSAI1CFGR_PLLN_Pos) == IM34DT05_PLLSAI1_N &&
           ((cfgr & RCC_PLLSAI1CFGR_PLLP) >> RCC_PLLSAI1CFGR_PLLP_Pos) ==
               IM34DT05_PLLSAI1_P_FIELD &&
           (cfgr & RCC_PLLSAI1CFGR_PLLPEN) != 0 &&
           (RCC->CCIPR & RCC_CCIPR_SAI1SEL) == RCC_SAI1CLKSOURCE_PLLSAI1;
}

// PLLSAI1 at N = 16, P = 2, SAI1 clocked from it. The radio core (CPU2)
// may touch RCC too: same semaphore as SystemClock_Config().
static bool im34dt05_sai_clock_on(void) {
    RCC_PeriphCLKInitTypeDef clock = {0};
    clock.PeriphClockSelection = RCC_PERIPHCLK_SAI1;
    clock.Sai1ClockSelection = RCC_SAI1CLKSOURCE_PLLSAI1;
    clock.PLLSAI1.PLLN = IM34DT05_PLLSAI1_N;
    clock.PLLSAI1.PLLP = RCC_PLLP_DIV2;
    clock.PLLSAI1.PLLSAI1ClockOut = RCC_PLLSAI1_SAI1CLK;  // Q and R stay off

    while (LL_HSEM_1StepLock(HSEM, CFG_HW_RCC_SEMID)) {
    }
    HAL_StatusTypeDef status = HAL_RCCEx_PeriphCLKConfig(&clock);
    LL_HSEM_ReleaseLock(HSEM, CFG_HW_RCC_SEMID, 0);
    return status == HAL_OK && im34dt05_sai_clock_ok();
}

// SAI1 clock off, then PLLSAI1 too (its VCO draws current) unless another
// of its outputs is in use.
static void im34dt05_sai_clock_off(void) {
    __HAL_RCC_SAI1_CLK_DISABLE();
    while (LL_HSEM_1StepLock(HSEM, CFG_HW_RCC_SEMID)) {
    }
    __HAL_RCC_PLLSAI1CLKOUT_DISABLE(RCC_PLLSAI1_SAI1CLK);
    if ((RCC->PLLSAI1CFGR &
         (RCC_PLLSAI1CFGR_PLLPEN | RCC_PLLSAI1CFGR_PLLQEN | RCC_PLLSAI1CFGR_PLLREN)) == 0U) {
        __HAL_RCC_PLLSAI1_DISABLE();
    }
    LL_HSEM_ReleaseLock(HSEM, CFG_HW_RCC_SEMID, 0);
}

// --- SAI ---------------------------------------------------------------------

// SAI1 block A, master receiver, free protocol, PDM interface with one
// microphone pair on D1/CK1: the register values HAL_SAI_Init() writes
// for the Arduino settings (8-bit slots, MSB first, strobe on the falling
// edge, NODIV with MCKDIV 25, FIFO threshold empty, 16-bit frame with a
// 1-bit frame sync active high at the start, slots 0 and 1).
static void im34dt05_sai_configure(void) {
    SAI_Block_TypeDef* sai = SAI1_Block_A;
    sai->CR1 = 0;  // SAIEN and DMAEN off (the block was just reset)
    SAI1->GCR = 0;
    sai->CR1 = SAI_xCR1_MODE_0 | SAI_xCR1_DS_1 | SAI_xCR1_NODIV |
               ((uint32_t)IM34DT05_SAI_MCKDIV << SAI_xCR1_MCKDIV_Pos);
    sai->CR2 = SAI_xCR2_FFLUSH;
    sai->FRCR = (IM34DT05_SAI_FRAME_BITS - 1U) | SAI_xFRCR_FSPOL;
    sai->SLOTR = ((uint32_t)(IM34DT05_SAI_SLOTS - 1) << SAI_xSLOTR_NBSLOT_Pos) |
                 (0x3U << SAI_xSLOTR_SLOTEN_Pos);
    SAI1->PDMCR = SAI_PDMCR_CKEN1;  // one microphone pair (MICNBR = 0)
    SAI1->PDMCR |= SAI_PDMCR_PDMEN;
}

static void im34dt05_sai_pins(uint32_t mode, uint32_t alt) {
    mp_hal_pin_config(IM34DT05_PIN_CLK, mode, MP_HAL_PIN_PULL_NONE, alt);
    mp_hal_pin_config(IM34DT05_PIN_DATA, mode, MP_HAL_PIN_PULL_NONE, alt);
    if (mode == MP_HAL_PIN_MODE_ALT) {
        mp_hal_pin_config_speed(IM34DT05_PIN_CLK, MP_HAL_PIN_SPEED_MEDIUM);
        mp_hal_pin_config_speed(IM34DT05_PIN_DATA, MP_HAL_PIN_SPEED_MEDIUM);
    }
}

bool im34dt05_sai_start(im34dt05_obj_t* o) {
    o->sai_on = true;  // from here a stop must undo the clock
    if (!im34dt05_sai_clock_on()) {
        return false;
    }
    __HAL_RCC_SAI1_CLK_ENABLE();
    __HAL_RCC_SAI1_FORCE_RESET();
    __HAL_RCC_SAI1_RELEASE_RESET();
    im34dt05_sai_pins(MP_HAL_PIN_MODE_ALT, GPIO_AF3_SAI1);

    if (!o->dma_ready) {
        // dma_init() clears the handle: set the callbacks after it.
        dma_init(&o->dma, &dma_SAI_1_A_RX, DMA_PERIPH_TO_MEMORY, o);
        o->dma.XferHalfCpltCallback = im34dt05_isr_dma_half;
        o->dma.XferCpltCallback = im34dt05_isr_dma_full;
        o->dma_ready = true;
    }

    im34dt05_sai_configure();
    if (HAL_DMA_Start_IT(&o->dma, (uint32_t)&SAI1_Block_A->DR, (uint32_t)o->dma_buf,
                         IM34DT05_DMA_BYTES) != HAL_OK) {
        return false;
    }
    o->dma_on = true;
#ifdef IM34DT05_DIAG
    CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
    DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;
#endif
    SAI1_Block_A->CR1 |= SAI_xCR1_DMAEN;
    SAI1_Block_A->CR1 |= SAI_xCR1_SAIEN;
    return true;
}

// Steps 1 to 3 of the ordered stop: SAIEN off and read back 0, DMAEN
// off, then the DMA channel off (what HAL_DMA_Abort() does, plus the
// read-back of CCR.EN), leaving the handle ready for HAL_DMA_Start_IT().
static void im34dt05_sai_halt(im34dt05_obj_t* o) {
    if (o->sai_on) {
        SAI1_Block_A->CR1 &= ~SAI_xCR1_SAIEN;
        for (uint32_t n = IM34DT05_STOP_SPINS; n > 0 && (SAI1_Block_A->CR1 & SAI_xCR1_SAIEN); n--) {
        }
        SAI1_Block_A->CR1 &= ~SAI_xCR1_DMAEN;
    }
    if (o->dma_on) {
        DMA_HandleTypeDef* h = &o->dma;
        __HAL_DMA_DISABLE_IT(h, DMA_IT_TC | DMA_IT_HT | DMA_IT_TE);
        __HAL_DMA_DISABLE(h);
        for (uint32_t n = IM34DT05_STOP_SPINS; n > 0 && (h->Instance->CCR & DMA_CCR_EN); n--) {
        }
        h->DmaBaseAddress->IFCR = DMA_ISR_GIF1 << (h->ChannelIndex & 0x1cU);
        h->DMAmuxChannelStatus->CFR = h->DMAmuxChannelStatusMask;
        h->State = HAL_DMA_STATE_READY;
        __HAL_UNLOCK(h);
        o->dma_on = false;
    }
}

// Step 5: pins back to analog, SAI1 clock and PLLSAI1 off.
static void im34dt05_sai_power_down(im34dt05_obj_t* o) {
    if (o->sai_on) {
        im34dt05_sai_pins(MP_HAL_PIN_MODE_ANALOG, 0);
        im34dt05_sai_clock_off();
        o->sai_on = false;
    }
}

void im34dt05_sai_sleep(im34dt05_obj_t* o) {
    im34dt05_sai_halt(o);
    im34dt05_sai_power_down(o);
}

void im34dt05_sai_stop(im34dt05_obj_t* o) {
    im34dt05_sai_halt(o);
    if (o->dma_ready) {
        // dma_deinit() turns the NVIC line off and forgets the handle; it
        // does not stop the channel, which im34dt05_sai_halt() did.
        dma_deinit(&dma_SAI_1_A_RX);
        o->dma_ready = false;
    }
    im34dt05_sai_power_down(o);
}
