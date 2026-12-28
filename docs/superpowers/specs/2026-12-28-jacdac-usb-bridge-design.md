# Jacdac over USB: exchange buffer and frozen base library

Status: approved by the maintainer on 2026-12-28, with one place for the address in all firmwares.

## Intent

While a program runs on the board, a web page connected by USB shows the real Jacdac
modules and their live values. MakeCode does it already. The same mechanism comes to
MicroPython, then to the STeaMi Python editor, to a dashboard page of the wiki, and
to the Arduino and CODAL firmwares. One contract for all: a page never has to know
which firmware runs.

## Goals

- The frames that a MicroPython program receives and sends reach the computer.
- Nothing to add to the program: it is enough that it uses `jacdac`.
- The base of the `jacdac` library is frozen in the firmware. Only the module drivers
  are installed.
- No RAM taken from the programs, and no cost when no page listens.

## Non-goals

- Commands from the page to the modules. The buffer has a place for them, which this
  version neither reads nor empties. They can contradict the program: a later decision.
- Showing modules when the program does not use `jacdac`.
- A change of DAPLink.

## Contract of the exchange buffer

Layout of `mbbridge.cpp` (pxt-jacdac), little endian, aligned on 4 bytes:

| Offset | Size | Content |
| ------ | ---- | ------- |
| 0 | 8 | signature `4A 44 6D 78 E9 C0 A6 B0` |
| 8 | 1 | number of the interrupt that the computer raises (LCD, 49) |
| 9 | 3 | zero |
| 12 | 256 | frame for the computer |
| 268 | 256 | frame for the board |

- Byte 2 of a frame is the size of its data. In the place for the computer: `0xFF` at
  start (nobody listens, nothing is queued), `0` when free.
- The first word of a frame is written last. The computer reads the frame, writes 0
  in the first word, then raises the interrupt through `NVIC_ISPR`: the next frame
  of the queue takes the place.
- The queue holds 10 frames. When it is full, the new frame is lost. After a page closes,
  11 old frames may wait: a page ignores the first 11 that it reads at its start.
- In `lightsleep()` the probe may not read the RAM: a page goes on after an error.

The address of the buffer is the word at `0x200327FC`, in every firmware: MicroPython,
Arduino, CODAL and MakeCode. It is the end of the 10 KB of SRAM2A open to the
application, which the linker scripts of the three fill from the bottom.

`0x2002FFFC`, the end of SRAM1, is the place of the MakeCode programs already
downloaded: a page looks there too, and checks the signature in both. The other
firmwares cannot use it. It is the write cache of the filesystem in MicroPython, and
the top of the stack in Arduino.

The RAM survives a reset and a new program: a page may find the buffer of the program
before. It must look at the other place when a buffer stays silent.

## Approaches

1. **C module in the firmware** (chosen). The interrupt answers at once, whatever the
   program does, and the buffer never moves.
2. Python only. No new firmware, but the program pays for each frame, and the garbage
   collector owns the buffer.
3. Frames printed on the serial port. They would mix with the console of the program.

## Design

### Module `_jacdac_bridge`

In `lib/jacdac/cmod/`, brought by `lib/jacdac/manifest.py`, as `lib/im34dt05/cmod`.

- `start()`: prepares the buffer, lowest priority for the interrupt, sets
  `DBGMCU_CR_DBG_SLEEP` (the probe reads the RAM while the core sleeps), writes the
  address. Called again: starts afresh.
- `log(buf, n)`: gives a frame to the computer or to the queue. Returns at once when
  nobody listens.
- The buffer and the queue are in SRAM2A, where about 9 KB are unused: nothing taken
  from the heap. That section is not zeroed at boot, so `start()` sets every field.
- After a soft reset the buffer stays valid and silent, until the program uses `jacdac`.

To check on a board, with the radio on: SRAM2A up to `0x20032800` is not used by the
radio stack. If it is, the place changes before any release.

### Library

- Frozen: `jacdac`, `jacdac_byteport`, `jacdac_port_stm32wb`, `jacdac_native`,
  `jacdac_sensor`, `jacdac_devices`, `jacdac_choose`.
- Installed, as today: one file per module (`jacdac_slider`, `jacdac_rgbring`...).
- The port gives `_jacdac_bridge` each frame that `poll()` returns, and each frame that
  `send()` has sent: the board does not hear its own frames, as its interrupts are off
  meanwhile. `jacdac.py` does not change. Without the C module, nothing changes.
- `package.json` lists the installed drivers only. A driver needs the firmware of its
  release or a newer one: the README says so.
- `.frozen` comes before `/flash/lib` in `sys.path`: an old copy of the base left on a
  board is ignored. It comes after the current folder.
- `lib/jacdac/.not-frozen` goes away. `tests/test_frozen_manifest.py` still protects
  the manifest.

### Size

Measured with `mpy-tool.py`: 11.2 KB for the seven files, native code maybe not
counted, so 14 KB at most. Estimate for the C module: 1 to 2 KB. Free in v0.91.6: 24 KB.
If less than 6 KB stay free, `jacdac_choose` (about 1.3 KB) goes back to the drivers.

## Order of delivery

1. `micropython-steami-lib`: C module, manifest, port, tests. The marker `.not-frozen` and the
   full `package.json` stay: the test of the frozen manifest reads the published fork.
2. `micropython-steami`: linker section for SRAM2A and `require("jacdac")`.
3. `micropython-steami-lib`: marker removed, `package.json` with the drivers only. Trial on a
   V1c before the merge, which releases the firmware.
4. Editor: link, decoder and panel in the shared packages; the index of the libraries
   and the simulator take the base from the firmware.
5. Wiki dashboard, then Arduino and CODAL. In CODAL the buffer goes to `codal-jacdac`, and
   MakeCode uses that one.

## Tests

- Host tests of the C queue: nobody listens, free place, full queue, order, first word
  written last, frame sizes 16 and 252.
- Mock tests of the port: each frame given once, no module, frame unchanged.
- On a V1c with the kit A: values followed for 10 minutes, no module restart, time of
  `Bus.poll()` with and without a page, radio on, soft reset, file written to `/flash`
  while a page listens, Ctrl-C.
