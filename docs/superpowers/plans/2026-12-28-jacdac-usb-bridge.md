# Jacdac USB bridge in the firmware: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** The MicroPython firmware gives the Jacdac frames to the computer, and holds the base of `jacdac`.

**Architecture:** Portable C for the buffer and its queue, a thin MicroPython module over it for the hardware, one hook in the port of the STeaMi.

**Tech stack:** C99, MicroPython user C module, pytest.

**Spec:** `docs/superpowers/specs/2026-12-28-jacdac-usb-bridge-design.md`

## Global constraints

- Signature `4A 44 6D 78 E9 C0 A6 B0`; address word `0x200327FC`; interrupt LCD (49), lowest priority.
- Queue of 10 frames; a frame is 16 to 252 bytes; the new frame is lost when the queue is full.
- `jacdac.py` does not change. Without the C module the library works as before.
- 6 KB of flash stay free.

## Review focus

- Wrong length given to `log()`: ignored, no write out of the buffer (task 1).
- Page closed, then opened again: the frames go on (task 1).
- `start()` called twice, after a soft reset: empty queue (task 1).
- Old firmware with the new library: no error (task 2).
- Old base left in `/flash/lib` with the new firmware: ignored (bench, task 4).

## Task 1: exchange buffer in C

Files: create `lib/jacdac/cmod/{jacdac_bridge.h,jacdac_bridge.c,jacdac_bridge_mod.c,micropython.mk}`,
`lib/jacdac/tests/host/test_bridge.c`, `tests/test_jacdac_bridge_host_mock.py`.

Produces: `jacdac_bridge_init(b, irqn)`, `jacdac_bridge_log(b, buf, n)`, `jacdac_bridge_next(b)`;
Python `_jacdac_bridge.start()` and `_jacdac_bridge.log(buf, n)`.

- [ ] Host cases: layout, silent_until_read, first_frame, queue_order, queue_full, sizes, bad_sizes, restart
- [ ] They fail to build, then pass
- [ ] MicroPython module, commit

## Task 2: hook in the port

Files: `lib/jacdac/jacdac_port_stm32wb.py`, `tests/test_jacdac_bridge_port_mock.py`.

- [ ] Tests: each frame given once with its length, nothing given when nothing came, no module
- [ ] Hook, commit

## Task 3: frozen base

Files: `lib/jacdac/manifest.py`; in `micropython-steami`: board linker script and `manifest.py`.

- [ ] Manifest with the seven files and `c_module("cmod")`
- [ ] Linker: 4 bytes reserved at the end of RAM2A, bridge memory in `.ram2a_bss`
- [ ] Build: symbols in SRAM2A, free flash above 6 KB, list of the firmware names updated

## Task 4: bench, then drivers only

- [ ] Trial firmware on a V1c, scenario of the spec
- [ ] `.not-frozen` removed, `package.json` and README for the drivers only
- [ ] Whole-branch review
