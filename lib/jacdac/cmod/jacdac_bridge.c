// SPDX-License-Identifier: GPL-3.0-or-later

#include "jacdac_bridge.h"

#include <string.h>

#define HEADER 12
#define MIN_DATA 4
#define MAX_DATA 240
// Size of the data, in the first word of a frame. 0: the place is free.
#define DATA_SIZE(word) (((word) >> 16) & 0xFF)
#define NOBODY 0xFF

static void put(jacdac_bridge_t* bridge, const uint32_t* words) {
    volatile uint32_t* place = bridge->exchange.to_host;
    size_t count = (HEADER + DATA_SIZE(words[0]) + 3) / 4;
    for (size_t i = 1; i < count; ++i) {
        place[i] = words[i];
    }
    place[0] = words[0];  // last: it says that the frame is there
}

void jacdac_bridge_init(jacdac_bridge_t* bridge, uint8_t irqn) {
    static const uint8_t magic[8] = {0x4A, 0x44, 0x6D, 0x78, 0xE9, 0xC0, 0xA6, 0xB0};
    memset(bridge, 0, sizeof(*bridge));
    bridge->exchange.irqn = irqn;
    bridge->exchange.to_host[0] = (uint32_t)NOBODY << 16;
    memcpy(bridge->exchange.magic, magic, sizeof(magic));
}

void jacdac_bridge_log(jacdac_bridge_t* bridge, const uint8_t* frame, size_t n) {
    if (DATA_SIZE(bridge->exchange.to_host[0]) == NOBODY || n < HEADER + MIN_DATA ||
        n > HEADER + MAX_DATA || n != (size_t)HEADER + frame[2] ||
        bridge->count == JACDAC_BRIDGE_QUEUE) {
        return;
    }
    uint32_t* words = bridge->queue[(bridge->first + bridge->count) % JACDAC_BRIDGE_QUEUE];
    memcpy(words, frame, n);
    ++bridge->count;
    jacdac_bridge_next(bridge);
}

void jacdac_bridge_next(jacdac_bridge_t* bridge) {
    if (bridge->count == 0 || DATA_SIZE(bridge->exchange.to_host[0]) != 0) {
        return;
    }
    put(bridge, bridge->queue[bridge->first]);
    bridge->first = (uint8_t)((bridge->first + 1) % JACDAC_BRIDGE_QUEUE);
    --bridge->count;
}
