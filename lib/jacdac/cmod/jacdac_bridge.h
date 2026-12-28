// SPDX-License-Identifier: GPL-3.0-or-later
//
// Exchange buffer of the Jacdac frames with the computer, which reads and
// writes the RAM through the debug probe while the program runs. Portable C,
// tested on the host. Same layout as mbbridge.cpp of pxt-jacdac. Contract:
// docs/superpowers/specs/2026-12-28-jacdac-usb-bridge-design.md.
//
// Nothing here is protected from interrupts: the caller does it.

#ifndef JACDAC_BRIDGE_H
#define JACDAC_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#define JACDAC_BRIDGE_QUEUE 10
#define JACDAC_BRIDGE_FRAME_WORDS 63  // 252 bytes: a header of 12, 240 of packets

typedef struct {
    uint8_t magic[8];
    uint8_t irqn;  // the interrupt that the computer raises
    uint8_t padding[3];
    volatile uint32_t to_host[64];
    volatile uint32_t to_board[64];  // not read by this version
} jacdac_exchange_t;

typedef struct {
    jacdac_exchange_t exchange;
    uint32_t queue[JACDAC_BRIDGE_QUEUE][JACDAC_BRIDGE_FRAME_WORDS];
    uint8_t first;
    uint8_t count;
} jacdac_bridge_t;

// Every field is set: the memory may hold anything.
void jacdac_bridge_init(jacdac_bridge_t* bridge, uint8_t irqn);

// Gives a frame of n bytes to the computer, or to the queue. Lost when nobody
// has read since the start, when the queue is full, or when n is not its size.
void jacdac_bridge_log(jacdac_bridge_t* bridge, const uint8_t* frame, size_t n);

// The next frame of the queue, if the computer has taken the last one.
void jacdac_bridge_next(jacdac_bridge_t* bridge);

#endif
