// SPDX-License-Identifier: GPL-3.0-or-later
//
// _jacdac_bridge: private MicroPython module, used by the Jacdac port of the
// STeaMi. It shows the frames of the line to the computer (jacdac_bridge.h).

#include "jacdac_bridge.h"
#include "py/mphal.h"
#include "py/runtime.h"

// After py/mphal.h, which it needs.
#include "irq.h"

// The word where the computer finds the address of the buffer: the last one
// of the 10 KB of SRAM2A open to the application, left free by the linker
// script of the board. The same in every firmware of the STeaMi.
#define ADDRESS_WORD (*(volatile uint32_t*)0x200327FC)

// The STeaMi has no segment LCD: its interrupt is free.
#define BRIDGE_IRQn LCD_IRQn

// In SRAM2A (linker script of the board), not to take from the heap. Not
// zeroed at boot: start() sets it before the interrupt is on.
static jacdac_bridge_t bridge __attribute__((section(".bss.jacdac_bridge"), aligned(4)));
static bool started;

void LCD_IRQHandler(void) {
    IRQ_ENTER(BRIDGE_IRQn);
    jacdac_bridge_next(&bridge);  // log() holds this interrupt while it runs
    IRQ_EXIT(BRIDGE_IRQn);
}

static mp_obj_t bridge_start(void) {
    HAL_NVIC_DisableIRQ(BRIDGE_IRQn);
    jacdac_bridge_init(&bridge, BRIDGE_IRQn);
    ADDRESS_WORD = (uint32_t)&bridge;
    // The probe reads the RAM while the core sleeps too.
    DBGMCU->CR |= DBGMCU_CR_DBG_SLEEP;
    // The lowest one: the line and the serial port must not wait.
    NVIC_SetPriority(BRIDGE_IRQn, IRQ_PRI_PENDSV);
    HAL_NVIC_ClearPendingIRQ(BRIDGE_IRQn);
    HAL_NVIC_EnableIRQ(BRIDGE_IRQn);
    started = true;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_0(bridge_start_obj, bridge_start);

static mp_obj_t bridge_log(mp_obj_t buf_in, mp_obj_t n_in) {
    mp_buffer_info_t info;
    mp_get_buffer_raise(buf_in, &info, MP_BUFFER_READ);
    mp_int_t n = mp_obj_get_int(n_in);
    if (started && n >= 0 && (size_t)n <= info.len) {
        // Only the interrupts of the lowest priority wait: the serial port of the
        // line has no FIFO, and would lose a byte in 10 us.
        uint32_t state = raise_irq_pri(IRQ_PRI_PENDSV);
        jacdac_bridge_log(&bridge, info.buf, n);
        restore_irq_pri(state);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(bridge_log_obj, bridge_log);

static const mp_rom_map_elem_t bridge_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__jacdac_bridge)},
    {MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&bridge_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_log), MP_ROM_PTR(&bridge_log_obj)},
};
static MP_DEFINE_CONST_DICT(bridge_globals, bridge_globals_table);

const mp_obj_module_t jacdac_bridge_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t*)&bridge_globals,
};

MP_REGISTER_MODULE(MP_QSTR__jacdac_bridge, jacdac_bridge_module);
