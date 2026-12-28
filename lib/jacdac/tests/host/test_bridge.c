// SPDX-License-Identifier: GPL-3.0-or-later
//
// Host tests of the exchange buffer (lib/jacdac/cmod/jacdac_bridge.c), run by
// tests/test_jacdac_bridge_host_mock.py: test_bridge <case>. Returns 0 on
// success, or prints the line of the first mismatch and returns 1.

#include <stddef.h>
#include <stdio.h>
#include <string.h>

#include "jacdac_bridge.h"

#define CHECK(condition)                                   \
    do {                                                   \
        if (!(condition)) {                                \
            printf("line %d: %s\n", __LINE__, #condition); \
            return 1;                                      \
        }                                                  \
    } while (0)

static struct {
    jacdac_bridge_t bridge;
    uint8_t guard[16];
} memory;
static jacdac_bridge_t* const bridge = &memory.bridge;
static uint8_t frame[256];

static const uint8_t* place(void) {
    return (const uint8_t*)bridge->exchange.to_host;
}

// A frame of `size` bytes of data, filled from `mark`.
static size_t make(uint8_t size, uint8_t mark) {
    for (size_t i = 0; i < sizeof(frame); ++i) {
        frame[i] = (uint8_t)(mark + i);
    }
    frame[2] = size;
    return (size_t)size + 12;
}

static void start(void) {
    memset(&memory, 0xA5, sizeof(memory));
    jacdac_bridge_init(bridge, 49);
}

// What the computer does once it has read the frame.
static void take(void) {
    bridge->exchange.to_host[0] = 0;
    jacdac_bridge_next(bridge);
}

static int layout(void) {
    static const uint8_t magic[8] = {0x4A, 0x44, 0x6D, 0x78, 0xE9, 0xC0, 0xA6, 0xB0};
    const uint8_t* bytes = (const uint8_t*)&bridge->exchange;
    CHECK(sizeof(jacdac_exchange_t) == 524);
    CHECK(offsetof(jacdac_exchange_t, to_host) == 12);
    CHECK(offsetof(jacdac_exchange_t, to_board) == 268);
    start();
    CHECK(memcmp(bytes, magic, 8) == 0);
    CHECK(bytes[8] == 49 && bytes[9] == 0 && bytes[10] == 0 && bytes[11] == 0);
    CHECK(bytes[12 + 2] == 0xFF);
    CHECK(bytes[268 + 2] == 0);
    return 0;
}

static int silent_until_read(void) {
    start();
    for (int i = 0; i < 20; ++i) {
        jacdac_bridge_log(bridge, frame, make(4, (uint8_t)i));
    }
    CHECK(place()[2] == 0xFF);
    take();
    CHECK(place()[2] == 0);
    return 0;
}

static int first_frame(void) {
    start();
    take();
    size_t n = make(9, 0x30);
    jacdac_bridge_log(bridge, frame, n);
    CHECK(memcmp(place(), frame, n) == 0);
    return 0;
}

static int queue_order(void) {
    start();
    take();
    // Three times round the queue.
    for (int i = 0; i < 33; ++i) {
        size_t n = make((uint8_t)(4 + i), (uint8_t)i);
        jacdac_bridge_log(bridge, frame, n);
        jacdac_bridge_log(bridge, frame, make((uint8_t)(4 + i), (uint8_t)(i + 100)));
        make((uint8_t)(4 + i), (uint8_t)i);
        CHECK(memcmp(place(), frame, n) == 0);
        take();
        make((uint8_t)(4 + i), (uint8_t)(i + 100));
        CHECK(memcmp(place(), frame, n) == 0);
        take();
        CHECK(place()[2] == 0);
    }
    return 0;
}

// The computer frees the place, and a frame comes before the interrupt.
static int late_interrupt(void) {
    start();
    take();
    for (int i = 0; i < 3; ++i) {
        jacdac_bridge_log(bridge, frame, make(4, (uint8_t)i));
    }
    bridge->exchange.to_host[0] = 0;
    jacdac_bridge_log(bridge, frame, make(4, 3));
    CHECK(place()[0] == 1);
    jacdac_bridge_next(bridge);
    CHECK(place()[0] == 1);
    take();
    CHECK(place()[0] == 2);
    take();
    CHECK(place()[0] == 3);
    return 0;
}

static int queue_full(void) {
    start();
    take();
    for (int i = 0; i < 30; ++i) {
        jacdac_bridge_log(bridge, frame, make(4, (uint8_t)i));
    }
    for (int i = 0; i < 1 + JACDAC_BRIDGE_QUEUE; ++i) {
        CHECK(place()[0] == i);
        take();
    }
    CHECK(place()[2] == 0);
    // The page is back: the frames go on.
    size_t n = make(4, 0x77);
    jacdac_bridge_log(bridge, frame, n);
    CHECK(memcmp(place(), frame, n) == 0);
    return 0;
}

static int sizes(void) {
    start();
    take();
    for (int size = 4; size <= 240; ++size) {
        size_t n = make((uint8_t)size, (uint8_t)size);
        jacdac_bridge_log(bridge, frame, n);
        CHECK(memcmp(place(), frame, n) == 0);
        take();
    }
    CHECK(bridge->exchange.to_board[0] == 0);
    for (size_t i = 0; i < sizeof(memory.guard); ++i) {
        CHECK(memory.guard[i] == 0xA5);
    }
    return 0;
}

static int bad_sizes(void) {
    start();
    take();
    jacdac_bridge_log(bridge, frame, 0);
    jacdac_bridge_log(bridge, frame, make(0, 1));
    jacdac_bridge_log(bridge, frame, make(4, 1) - 1);
    jacdac_bridge_log(bridge, frame, make(4, 1) + 1);
    jacdac_bridge_log(bridge, frame, make(241, 1));
    jacdac_bridge_log(bridge, frame, make(255, 1));
    CHECK(place()[2] == 0);
    CHECK(bridge->count == 0);
    return 0;
}

static int restart(void) {
    start();
    take();
    for (int i = 0; i < 5; ++i) {
        jacdac_bridge_log(bridge, frame, make(4, (uint8_t)i));
    }
    jacdac_bridge_init(bridge, 49);
    CHECK(place()[2] == 0xFF);
    take();
    CHECK(place()[2] == 0);
    return 0;
}

int main(int argc, char** argv) {
    static const struct {
        const char* name;
        int (*run)(void);
    } cases[] = {
        {"layout", layout},
        {"silent_until_read", silent_until_read},
        {"first_frame", first_frame},
        {"queue_order", queue_order},
        {"queue_full", queue_full},
        {"late_interrupt", late_interrupt},
        {"sizes", sizes},
        {"bad_sizes", bad_sizes},
        {"restart", restart},
    };
    for (size_t i = 0; argc == 2 && i < sizeof(cases) / sizeof(cases[0]); ++i) {
        if (strcmp(argv[1], cases[i].name) == 0) {
            return cases[i].run();
        }
    }
    printf("unknown case\n");
    return 2;
}
