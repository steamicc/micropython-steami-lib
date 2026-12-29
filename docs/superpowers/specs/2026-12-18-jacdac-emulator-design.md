# Jacdac module emulator on a second STeaMi: design

Date: 2026-12-18. Project 1 of 3 (see "Three projects" below). Issue:
https://github.com/steamicc/micropython-steami-lib/issues/786.

## Intent

`lib/jacdac` drives the KittenBot Jacdac kit A modules. Its bench tests
(`tests/test_jacdac_hardware.py`) need real modules and someone to press, turn and unplug
them; most event paths (presses, restarts, unplugging, two modules of the same kind) are only
checked on PC against `tests/fake_machine/jacdac_line.py`.

The emulator is a second STeaMi (a bench V1b) wired to the tested board's Jacdac connector. It
plays kit A modules on the real line, at 1 Mbit/s with breaks, and a PC drives it over its USB
serial port: "plug a Keycap", "press it", "turn the knob 3 clicks", "restart the slider",
"unplug it". The tested board then runs the library on real hardware and a pytest suite checks
what it saw, with nobody at the bench.

## Three projects, one protocol

The user wants an Arduino emulator too, to compare the two and cross-validate: the same scenario
suite run against either emulator, facing either library.

|                          | MicroPython emulator | Arduino emulator |
| ------------------------ | -------------------- | ---------------- |
| MicroPython library      | project 1            | project 2        |
| Arduino library          | project 3            | project 3        |

1. **This project** (micropython-steami-lib): the serial control protocol, the MicroPython
   emulator, the PC client, and the scenario suite against the MicroPython library.
2. **arduino-steami-lib**: an Arduino emulator speaking the same protocol, reusing
   `JacdacUartPort` and `JacdacFrame`. It runs this project's scenario suite unchanged
   (`--emulator-port` on it). It can add what MicroPython cannot do reliably: check the tested
   board's physical layer (break, gap, final break) and drop frames without a final break, as
   STM32 modules do.
3. **arduino-steami-lib**: the scenario suite against the Arduino library.

Each project has its own issue, branch, pull request and plan. This document fixes the protocol
(the contract for projects 2 and 3) and designs project 1 in detail.

## Goals

- Every kit A module kind can be emulated: Keycap Button, Rotary Button, Slider, Light Sensor,
  Magnet Sensor, RGB Ring; several at once, including two of the same kind.
- Scenario actions: plug, unplug, plug back, restart, press, release, click, turn, set a
  reading, magnet in and out, stop answering gets or acks (fault injection), and read back what
  the board wrote (ring pixels, brightness, current cap, identify).
- A PC client (`tests/runner/jacdac_emulator.py`) that starts the emulator and sends commands,
  usable by the Arduino side later (plain Python, no MicroPython-only code).
- A hardware scenario suite (`tests/test_jacdac_emulated_hardware.py`) against `lib/jacdac` on
  the tested board, skipped without `--port` and `--emulator-port`.
- The module model (announce, get, set with ack, event counter and repeats) shared between the
  PC fake line and the emulator, so the PC tests already check it.

## Non-goals

- **Imitating the KittenBot firmware.** The emulator follows the Jacdac specification. The real
  modules restart under board traffic
  ([micropython-steami-lib#784](https://github.com/steamicc/micropython-steami-lib/issues/784));
  the emulator does not. A run on real modules (`tests/test_jacdac_hardware.py` and the bench
  protocol of #784) stays required before each release of `lib/jacdac`; the emulator suite does
  not replace it.
- Checking the tested board's physical layer timing (project 2).
- Running in CI: there is no runner with boards. The suite is run by hand on the bench.
- The silence of the Ultrasonic Sensor of the kit B on a STeaMi (#866): its kind, added later,
  answers as a module that works (see "Ultrasonic Sensor").
- Changing the public API of `lib/jacdac`.

## Anti-goals

- A green emulator suite read as "works with the modules". The README of the emulator and the
  docstring of the suite say what it does not cover (above).
- The emulator hiding a library bug by sharing it: the emulator reuses `pack_frame`,
  `frame_end` and `iter_packets` from `lib/jacdac`, and sends with the send sequence of
  `Bus._write` (see "Emulator on the board"). Those are already checked on PC against an
  independent frame builder (`frame()` in `jacdac_line.py`) and on real modules. The emulator
  never reuses the client side (devices table, `get`/`set`, binding, modules).
- Touching a shared board without every live session's "libre".

## Hardware

Checked on the schematics, page 14, indices B1 and C (identical Jacdac block):

- PB6 (TX) and PB7 (RX) are joined through R48 and R49 (0 Ω), then R47 (220 Ω), FB2 and C42
  (33 pF) to J5 and J6. Each board receives every frame it sends.
- D12 (3V3) and D13 (value not printed, to be confirmed) clamp the data line to GND; D14 (5 V)
  clamps `5V_JD_PWR` to GND. None is in series: they are protections.
- `5V_JD_PWR@100mA` comes from an always-on boost converter through a Schottky diode (D25, page
  5). The cable between the two boards has **its 5 V wire cut**: only GND and data are joined.
  Both boards are powered by their own USB.
- Both TX pins are open drain with pull-up at rest (the library already does this): two pull-ups
  in parallel, no conflict.

Bench rules (`~/sandbox/steamicc/CLAUDE.md`): every live session's "libre" before touching either
board; the V1b is flashed with the current MicroPython firmware release before the first run;
both boards are given back under `battery_status` (volume back, no `FAIL.TXT`, serial output at
115200). The ports are found by board serial number (`/dev/serial/by-id/`), never guessed.

## Approaches considered

- **A. MicroPython loop, text commands (chosen).** The emulator runs a foreground loop on the
  V1b: poll the Jacdac UART and answer at once, send due announces and event repeats, read the
  USB serial port without blocking. Commands are text lines; answers are JSON lines. Fast
  answers (a few ms against the library's 30 ms get timeout), commands well synchronised with
  checks, reuse of the library's framing. Cost: a small command parser.
- **B. MicroPython in the background, commands as Python calls.** A timer polls the line;
  the PC sends `emu.press(...)` with `mpremote resume exec`. No parser, but about one second per
  command (one mpremote process each), and a 50 ms timer misses the 30 ms get timeout unless
  sped up. Dropped.
- **C. Arduino only.** Best timing and physical-layer checks, but no reuse of `pack_frame` or the
  Python model. Not dropped: it becomes project 2, for cross-validation, behind the same
  protocol.

The user chose A to start, then C as project 2.

## Control protocol (contract for projects 2 and 3)

USB serial, text, one command per line (`\n`), ASCII. Every command gets exactly one answer line:

- `OK <json>` on success; `<json>` is an object, `{}` when there is nothing to say.
- `ERR <message>` on a bad command, unknown module, wrong kind for the action.

Any other line the emulator prints (boot banner, tracebacks) does not start with `OK ` or
`ERR `, and the client ignores it. The emulator prints `READY {"protocol": 3}` once, when it is
listening; the client waits for it.

Line rules, the same in both emulators:

- Bytes 0x03 (Ctrl-C) are ignored inside a line: the client writes `\x03\x03` without a line
  end to stop a MicroPython program, and an Arduino emulator receives them as plain bytes.
- An empty line answers `ERR` (as any bad command).
- A line longer than 256 characters is dropped whole, with no answer; the next line is read
  normally.
- The client probes a running emulator with `\nhello\n`: the leading line end ends whatever
  was left on the line (the `\x03\x03` of a previous `stop()`), and the client ignores the
  `ERR` that the empty line or the leftover may get.

A module is named by its device id, 16 hex digits. `plug` gives it.

| Command | Effect | Answer |
| --- | --- | --- |
| `hello` | nothing | `{"protocol": 6, "impl": "micropython"}`; `{"protocol": 6, "impl": "arduino", "physical": true}` for the Arduino emulator (the client keeps it as `capabilities`; the MicroPython emulator has no `physical` key) |
| `reset` | unplug and forget every module, clear the delayed actions; the Arduino emulator also turns the physical check off and restores its settings | `{}` |
| `plug <kind> [<id>]` | add a module and start announcing it (first announce at once); `<id>` defaults to a fixed id per kind and per order (first Keycap, second Keycap…), so runs are repeatable. `ERR id already plugged` when a module with that id is plugged (unplugged ones included) | `{"id": "<id>"}` |
| `unplug <id>` | stop announcing and answering; the module keeps its state | `{}` |
| `replug <id>` | announce and answer again, same restart counter | `{}` |
| `replug <id> cold` | as `replug`, for a module that also lost its supply: it starts again, as after a `restart` | `{}` |
| `restart <id> [<ms>]` | as a power cycle: restart counter back to 1, event counter back to 0, registers back to their defaults (Rotary position 0, ring pixels off), and an announce at once. Since protocol 6, with `<ms>` (an integer, 0 or more) the first announce leaves `<ms>` later: meanwhile the module answers and tells its events, as one that started again and has not announced yet. `ERR restart not visible yet` while the module has not announced since its last start (`plug`, `restart`, `replug <id> cold`): the board would see one restart for two. Until protocol 5 the `ERR` lasted until a counter above 1 was announced, because the library then saw a reset only when the counter went down; it now takes the same counter again, below 15, for a restart, and a second `restart` before the next announce (523 ms) makes the module announce the counter 1 twice. `ERR` for an unplugged module (`replug` it first). A test finds out whether `<ms>` is taken with `restart 0000000000000000 0`: `ERR unknown module …` with it, `ERR wrong number of arguments` without | `{}` |
| `press <id>` / `release <id>` | button pressure 1 / 0, event down (0x01) / up (0x02) | `{}` |
| `click <id> [<n>]` | `n` presses (default 1), 50 ms down, 50 ms up | `{}` |
| `turn <id> <clicks>` | Rotary position += clicks (signed) | `{"position": <int>}` |
| `level <id> <percent>` | Slider position, Light reading, or Magnet strength, 0-100 (Magnet: negative for the other pole) | `{}` |
| `magnet <id> in` / `out` | Magnet strength to 50 % and event active (0x01), or 0 % and inactive (0x02) | `{}` |
| `mute <id> get\|ack\|none` | stop answering gets, stop acking sets, or back to normal | `{}` |
| `state <id>` | read back what the board did | see below |
| `stats` | traffic seen since the last `stats`: `frames` counts the frames received with the command flag (what the board sent, not the emulator's own echo); `gets`, `sets` and `commands` count their packets; `bad_crc` counts runs of bytes that were not a whole frame | `{"frames": n, "gets": n, "sets": n, "commands": n, "bad_crc": n}` |
| `physical on` | Arduino only: start checking the physical layer (sample the line, measure each frame, judge it as a module receiver would); counters cleared | `{}` |
| `physical off` | Arduino only: stop the check | `{}` |
| `physical rx_ready <us>` | Arduino only: the receiver's ready delay, 0-200 µs | `{}` |
| `physical panic_window <us>` | Arduino only: the window of the panic judgement, 0-20 µs | `{}` |
| `physical` | Arduino only: read the counters, then clear them | `{"on", "rx_ready_us", "panic_window_us", "frames", "unmeasured", "lost_samples", "dropped", "would_panic", "drop": {timeout, short, crc, size, uart}, "out_of_spec": {start_pulse, start_gap, byte_gap, end_gap, end_pulse, frame_gap}, "last": {start_pulse_us, start_gap_us, byte_gap_us, end_gap_us, end_pulse_us, frame_gap_us}}` (µs with two decimals, or `null`); see the Arduino design of the check |
| `after <ms> <command>` | run `<command>` `<ms>` after now; the answer is for scheduling, the command's own answer is dropped | `{}` |

The kit B adds `climate`, `force`, `gesture` and `power`, described with its modules (see "Kit B").

Kinds: `keycap`, `rotary`, `slider`, `light`, `magnet`, `ring`, and since protocol 2 `env`,
`accelerometer`, `relay`, `haptic`, `servo`, `strip`, `power`, and since protocol 3 `moisture`,
`solar`, `sonar` (see "Climate Action Kit"), then `ultrasonic` (see "Ultrasonic Sensor"), and since
protocol 4 `dial`, `touch`, `lights`, `line` (see "Other modules of the Climate Action Kit").

`state <id>` answers `{"kind", "plugged", "restarts", "registers": {"<index>:<reg hex>":
"<hex bytes>"}, "writes": [[index, reg, "<hex>"], …], "commands": [[index, command, "<hex>"],
…], "dropped": n, "gets": n}`. `writes` and `commands` are emptied by each `state` and keep the
last 32 entries each; `dropped` counts the older ones lost. `restarts` is the restart counter
of the last announce sent, what the library saw (0 before the first announce, and right after
a `restart` until its announce). For the ring, the pixels are register `1:002`, the brightness
`1:001`, the current cap `1:007`.

Value conversions mirror the library's, so a test can compare exactly:

- u0.16 (Light, button pressure): `round(percent * 65535 / 100)`.
- Slider: 8-bit steps, as the kit slider: high byte `round(percent * 255 / 100)`, low byte 0.
  Tests allow 0.5 percentage point.
- i1.15 (Magnet): `round(percent * 32767 / 100)`, negative for the other pole.
- Rotary: register only; `turn` sends no event (the encoder service has none the library uses).

`after` is for delays relative to an action, measured on the emulator's clock (for example
"release 300 ms after the press"). The start of a board script is synchronised by a handshake
(see the scenario suite).

Projects 2 and 3 implement and use this table as is. A change to the protocol bumps `protocol`
and is made in both emulators.

## Module model

Per kind, as on the bench (service classes and product identifiers from `lib/jacdac` and its
mock tests):

| Kind | Services (index 1, 2…) | Product id | Registers (service 1 unless said) |
| --- | --- | --- | --- |
| keycap | button `0x1473A263` | 926152985 | `0x101` pressure u0.16 |
| rotary | rotary encoder `0x10FA29C9`, button `0x1473A263` | 984959466 | `0x101` position i32; service 2 `0x101` pressure |
| slider | potentiometer `0x1F274746` | 1054684252 | `0x101` position u0.16, 8-bit steps |
| light | light level `0x17DC9A1C` | 1017391393 | `0x101` reading u0.16 |
| magnet | magnetic field level `0x12FE180F` | 1018441315 | `0x101` strength i1.15 |
| ring | LED `0x1609D4F0` | 924243657 | `0x182` num_pixels (8), `0x001` brightness (`0x64`), `0x002` pixels, `0x007` max_power (75 mA), `0x107` variant (2) |

Every sensor service also answers `0x003` (streaming_samples, 0) and `0x004`
(streaming_interval, 100 ms). Writing N to `0x003` sends N readings of `0x101`, one every
102 ms, and counts `0x003` down to 0. A button answers `0x180` = 0; the rotary encoder `0x180` =
20 and `0x181` = 1; the slider and the magnet `0x107` = 1; the ring `0x180` = its brightness. A
set of a register the service lacks is acked and dropped. All read on the kit.

Control service (index 0): announce (every 523 ms, restart counter in the low 4 bits of the
flags, climbing to 15 then staying, as `Bus._announce` expects; the other flags are `0x0310`:
status light, acks and broadcast supported, as read on the kit), `0x181` product identifier,
command `0x81` identify (recorded).

Behaviour, as `FakeJacdacDevice` today:

- A get of a known register answers with its value; an unknown register gets no answer.
- A set stores the value, and acks (service index `0x3F`, command = the frame's CRC) when the
  frame asks for it. A ring with 8 pixels takes a `0x002` write of 24 bytes.
- An event: command `0x8000 | counter << 8 | code`, counter 1 to 127 then back to 1, sent three
  times, at 0, 20 and 120 ms (read on the kit Rotary Button, 2026-12-23). A new event of the
  module replaces the third copy of the one before; a restart drops the copies left.
- A button held down sends a hold event (`0x81`) every 500 ms, with the time since the press
  (u32, ms), updated in each copy; its up event (`0x02`) carries how long it was down (u32, ms). The down event and
  the magnet's events have no payload. Read on the kit Keycap and Rotary Buttons.
- Frames with the command flag addressed to another id are ignored; broadcasts are handled as
  `FakeJacdacDevice` does (kit modules ignore the announce request); frames without the command
  flag (the emulator's own echo, other modules) are ignored.

### Kit B (protocol 2)

Read on the real modules on 2026-12-24, except the strip and servo registers, which follow the
specification.

| Kind | Services (index 1, 2…) | Product id | Registers (service 1 unless said) |
| --- | --- | --- | --- |
| env | temperature `0x1421BAC7`, humidity `0x16C810B8` | `0x3B86B4D2` | `0x101` reading i22.10 and u22.10 |
| accelerometer | `0x1F140409` | `0x3D771E1C` | `0x101` forces, 3 x i12.20 |
| relay | `0x183FE656` | `0x317F1A95` | `0x001` active (0) |
| haptic | `0x183FC4A2` | `0x31F09E86` | none; the `0x80` command is recorded |
| servo | `0x12FC9103` twice | `0x36BE6512` | both services: `0x001` enabled (0), `0x002` angle i16.16 (0), kept between `0x110` min_angle (0) and `0x111` max_angle (180) |
| strip | `0x126F00E0` | `0x3D9D8AE4` | `0x001` brightness (15), `0x007` max_power (200 mA), `0x081` num_pixels (15), `0x180` = brightness |
| power | `0x1FA4C95A` | `0x3C8BAEF1` | `0x181` power_status (1, powering) |

- The two sensors sleep after a power-up or a restart: `0x103` is 3, the reading is zeros
  (accelerometer) or gets no answer (env). Writing 1 to `0x001`, asking for the reading or for
  samples wakes the service: `0x103` is 1, and the readings are true after 77 ms (accelerometer),
  109 ms (humidity) or 175 ms (temperature). `0x103` is then 0 for the accelerometer; for the env,
  only once a reading was asked or streamed. Writing 0 to `0x001` ends the samples and puts it
  back to sleep.
- A Power module is two devices, one per channel: `plug power` twice for a whole module.
- A strip runs the program `setall` + `show` of `RgbStrip`: `state` then gives `pixels` (hex, the
  whole strip) and `shows` (how many were drawn) instead of the programs. Any other program is
  kept in `commands`.

| Command | Effect |
| --- | --- |
| `climate <id> <celsius> <percent>` | the readings of an env |
| `force <id> <x> <y> <z>` | forces in g, -16 to 16, in the axes of the library (`0 0 -1`: flat, components up); sends no gesture |
| `gesture <id> <name>` | the event of a gesture, named as `Accelerometer.GESTURES`; answers `{"told": false}` if the module sleeps |
| `power <id> <status>` | `disallowed`, `powering`, `overload` or `overprovision`, and its event if it changes |

A `restart` keeps the climate and the forces: they belong to the room, not to the module. The
Arduino emulator plays these modules in the same way, `replug <id> cold` included, since
[arduino-steami-lib#724](https://github.com/steamicc/arduino-steami-lib/pull/724).

### Climate Action Kit (protocol 3)

Three sensors of Forward Education. **No real module was tried**: the services and the product ids
come from the [Jacdac catalog](https://github.com/microsoft/jacdac/tree/0c480fa7d79025f23ec18fd5bcb2f48b3b3056c6/devices/forward-education),
the readings from the specification of the services.

| Kind | Service | Product id | Reading (`0x101`) | Command |
| --- | --- | --- | --- | --- |
| moisture | soil moisture `0x1D4AA3B3` | 870361737 | u0.16, 0 dry, 1 wet | `level <id> <percent>`, 0 to 100 |
| solar | light level `0x17DC9A1C` | 1005257879 | u0.16 | `level <id> <percent>`, 0 to 100 |
| sonar | distance `0x141A6B8A` | 926591985 | u16.16 metres | `distance <id> <cm>`, 0 to 1000 |

The sleep is an **assumption**: these kinds start asleep and answer zeros until woken, as the
reference firmware of Microsoft for STM32 (jacdac-c) does, and are ready after 100 ms, a made-up
delay. The firmware of the modules is not public; they may as well measure all the time. No
variant, minimum, maximum or error register is answered. A `restart` keeps the readings, as for
the kit B.

The Arduino emulator got these three kinds before those of the kit B, and answered protocol 1 until
it had them all: the number does not tell which kinds an emulator plays. A test plugs the kind it needs,
and is skipped on `ERR unknown kind <kind>`. The two emulators take the opposite assumption about
the sleep, so that the library meets both:

| | MicroPython emulator | Arduino emulator |
| --- | --- | --- |
| After a power-up | asleep, zeros until woken | measures at once, no `0x103` register |
| Reading before any command | 50 % or 50 cm | 0 |

A test sets the readings before it compares them.

### Ultrasonic Sensor

The kind `ultrasonic` is the distance sensor of the kit B: service `0x141A6B8A`, product id
983895657, both from the Jacdac catalog. It answers as `sonar` does, `distance <id> <cm>`
included, with the same assumption about its sleep. The real module was seen only twice, for a
short time, before it went silent
([micropython-steami-lib#866](https://github.com/steamicc/micropython-steami-lib/issues/866)):
a driver that passes on this kind is not proven on the module.

### Other modules of the Climate Action Kit (protocol 4)

| Kind | Services, in order | Product id | Commands |
| --- | --- | --- | --- |
| dial | button `0x1473A263`, rotary encoder `0x10FA29C9` | 932148851 | those of `rotary` |
| touch | button `0x1473A263` | 1064434129 | those of `keycap` |
| lights | LED `0x1609D4F0` | 1054009247 | none, as `ring` |
| line | reflected light `0x126C4CB2`, three times | 1000568338 | `line <id> <1> <2> <3>`: light sent back, 0 to 100 |

Services, order and product ids come from the Jacdac catalog, the eight pixels of `lights` from the
MakeCode extension of the kit. **Nothing was read on a real module**: the 20 clicks per turn and the
other registers are those of the kit A. The `line` sleeps as the three sensors above do.

### pH Sensor (protocol 5)

| Kind | Service | Product id | Reading (`0x101`) | Command |
| --- | --- | --- | --- | --- |
| ph | acidity `0x1E9778C5` | 931094303 | u4.12 | `ph <id> <value>`, 0 to 14 |

A module of Forward Education, from the Jacdac catalog: **nothing was read on a real module**. It
sleeps as the three sensors above do, with the same assumption, and reads 7 before any command (0 on
the Arduino emulator, which measures at once).

### Where the model lives

The model lives in one module that runs on CPython and MicroPython
(`tests/jacdac_emulator/jacdac_model.py`): it turns a received packet into answer packets and
holds the state; it does not build frames. `FakeJacdacDevice` keeps its constructor and
attributes (every existing mock test passes unchanged) and uses the model inside; the PC
`frame()` builder stays independent of the library.

## Emulator on the board

`tests/jacdac_emulator/jacdac_emulator.py`, run on the V1b:

- A `Bus` subclass from `lib/jacdac` for the line: same pin setup as `get_bus()`, same `poll`.
  It overrides the frame dispatch: it needs the whole frame (CRC for acks, command flag) where
  `Bus._packet` gets packets. No background timer: the main loop polls.
- It overrides `_write` with the exact send sequence of `Bus._write` (wait for a frame being
  received, TX to push-pull, break, `pause()`, bytes, wait for transmission complete, final
  12 µs break, open drain at rest), as a **background frame**: every interrupt of the NVIC is
  off during the frame but the one of the REPL UART. With all of them off (`disable_irq()`, as
  for the frames of a program), the emulator board loses REPL bytes: the STeaMi REPL is LPUART1
  at 115200 baud with no FIFO, so a command character arriving during the 0.3-0.5 ms of a frame
  overruns. The copied sequence is guarded by a PC test: on the fake line, the log of
  `EmulatorBus._write(frame)` equals that of `Bus._write(frame)` with the `disable_irq`,
  `enable_irq`, `irqs_off` and `irqs_on` entries removed. (Until 2026-12-27 a background frame
  left every interrupt on; issue #916.)
- Main loop: poll the UART; answer the frames addressed to a plugged module; send due announces
  (each module on its own 523 ms phase, so announces do not all collide); send due event
  repeats and delayed actions; read a command line if one is complete (`select.poll` on
  `sys.stdin`, no blocking read) and print its answer. Ctrl-C stops it.
- Printing: a write blocks at 115200 baud (about 175 ms for a 2 KB `state` answer), so the
  lines are queued and each turn writes at most 32 characters of the first one (about 3 ms),
  between two polls of the line. Lines never mix; a `LOG` line is dropped when 8 lines wait,
  an answer never. The protocol does not change.
- Before sending, `Bus._write` already waits for the line to be free; the emulator does not
  answer while a frame is arriving.
- Collisions: the line has no arbitration, as on a real Jacdac bus, and the suite does not
  assume zero loss. The emulator lowers the risk with a quiet rule: nothing it sends (answers,
  announces, event repeats) goes out less than 2 ms after the last byte received. So an answer
  leaves 2 to 3 ms after the frame that asked for it, well within the library's 30 ms get
  timeout; answers go out first, then the announces and event repeats due in the same turn. Lost frames are absorbed by the library's own
  retries (two per get or set) and the three copies of each event. `stats` reports `bad_crc` so
  a run can show how often it happened. `mute` drops every attempt, so a muted module is never
  mistaken for a collision.
- Memory: no allocation per loop turn when nothing happens (as `Bus._poll`): stdin is checked
  with `ipoll`, and `due()` returns a shared empty tuple at once when no answer, event copy,
  delayed action or announce is due; answers built once per frame. stdin is read as bytes, so
  line noise above 0x7F does not wait for UTF-8 continuation bytes.
- Times: the core compares times as differences; the loop gives it a millisecond count made
  monotonic with `ticks_diff`, since `ticks_ms()` wraps at 2^30 ms on the board.

## PC client

`tests/runner/jacdac_emulator.py`, class `JacdacEmulator(port)`:

- `start()`: opens the port with mpremote's `SerialTransport`, enters the raw REPL, mounts a
  temporary folder holding the sources (the library's `jacdac.py`, the model and the emulator)
  with `mount_local`, as `mpremote mount` does for the other hardware tests, and starts
  `jacdac_emulator.run()` with `exec_raw_no_follow`, without waiting for the end of the
  program. A mount rather than code pasted in the REPL, because the emulator imports `jacdac`
  and pasted code gives it no module to import. From then on the program runs inside the raw
  REPL: the bytes the client writes reach `sys.stdin` unchanged (only Ctrl-C, 0x03, is special)
  and what the program prints comes back as plain lines, read through the transport so that the
  mount's file requests are still served; the raw-REPL end markers only appear when the program
  stops. The client keeps the lines starting with `READY `, `OK ` or `ERR `; it waits for
  `READY`.
- The REPL goes through the DAPLink serial bridge at 115200 baud: about 25 KB of sources take
  a few seconds to import, once per session. Nothing is written to the V1b's `/flash`: always
  the worktree's code, no dependency on `mpremote cp` (known to hang on some firmwares).
- `command(line)` sends one line, returns the decoded JSON of `OK`, raises on `ERR`, on a
  malformed `OK` or on a timeout (1 s). Before writing, and again after a timeout, it drops the
  kept lines nobody waits for, so a late answer is never taken for the next command's.
- Small helpers that only format commands (`plug`, `press`, `after`…).
- `stop()`: Ctrl-C, closes the port.

The Arduino emulator of project 2 is started differently (flashed once), so `start()` probes
with `\nhello\n` first (see the line rules) and skips the upload when `impl` is `arduino`.

## Scenario suite

`tests/test_jacdac_emulated_hardware.py`, marker `hardware`, a new `--emulator-port` option in
`tests/conftest.py`. The file skips itself unless both `--port` and `--emulator-port` are given;
the global rule for other hardware tests (`--port` only) does not change. A session-scoped
fixture starts the emulator; each test begins with `reset`. The tested board runs `lib/jacdac`
through `MpremoteBridge` as `tests/test_jacdac_hardware.py` does.

**Handshake.** Each `mpremote` run soft resets the tested board and starts the bus again
(600 ms of discovery, then binding), with a startup time that varies. An event sent before the
module object subscribed is lost. So `MpremoteBridge` gets a streaming mode: it starts the
script, hands each output line to the test as it arrives, and returns the result at the end.
A board script prints `SYNC <name>` once bound and subscribed; on that line the test sends the
emulator its actions (with `after` for the delays between them); the script then waits a fixed
time (about 1 s, generous) and checks. A scenario that needs several phases prints several
`SYNC` lines. Restart scenarios wait at least 1 s after `plug` (two announces) before
`restart`.

Scenarios (one test each, or a few per module):

- Discovery: six modules plugged; `bus.devices()` gives their ids and classes;
  `jacdac.devices()` names them (product id read).
- Keycap: `after` a click; `was_pressed()` true once; three clicks give `get_presses() == 3`;
  `is_pressed()` while held.
- Rotary: turns of +3 and -1 give the position; the push button counts as on a Keycap.
- Slider, Light: a `level` gives the reading within one step of rounding.
- Magnet: `in` and `out` give `is_detected()` and `was_detected()`; strength follows `level`.
- Ring: `fill()` writes the pixels; default brightness 26; `max_power` 60, then 30 each with two
  rings; `clear()` at the end.
- Restart: a Keycap restarted between two clicks; both counted (event counter starts again);
  a restarted ring gets its brightness and cap written again.
- Restart announced late (protocol 6, `restart <id> <ms>`): a press told before the announce is
  counted; a Sonar Sensor read before the announce gives no zero.
- Second restart with the same counter (protocol 6, two `restart` 400 ms apart): the press that
  follows is counted, a ring and a servo are configured again, a Sonar Sensor gives no zero.
  These scenarios skip, saying why, on an emulator that cannot play them, and fail with
  "scenario not played" when the announces read by the board are not the intended ones.
- Unplug: after `unplug`, `is_connected()` false within `GONE_MS` plus margin, readings `nan`,
  message J01; after `replug`, bound again.
- Two of a kind: two Keycaps; `KeycapButton(0)` and `KeycapButton(1)` get different ids; message
  J02; `choose()` binds to the one clicked.
- Faults: `mute get` gives `nan` and the device marked mute, back after the next announce;
  `mute ack` makes `set` report failure.
- `identify()` reaches the emulator (`commands` in `state`).
- Traffic: `stats` after a loop of `position()` calls, printed, for the #784 discussion (no
  assertion: the rate depends on the #784 fix).

Timing margins are generous (hundreds of ms): the suite checks behaviour, not speed. When the
#784 fix lands (a reply younger than 50 ms reused), reading tests wait more than 50 ms after a
`level`.

## Tests on PC

- The model: mock tests on CPython (announce payload, get, set and ack, events, restart).
- The command parser and the loop: the emulator runs on CPython with the fake `machine` of
  `load_jacdac()`, and a fake wire joins its UART to a library `Bus` on the same fake clock: the
  library discovers emulated modules, reads, sets, gets events, all on PC. This is where most
  of the protocol is tested; the bench suite then only confirms on real hardware.
- The client: against a fake serial port (answer lines, `ERR`, timeout, stray lines ignored).

## Designer's calls (made after the builder check, open to correction)

- Handshake by `SYNC` lines and a streaming `MpremoteBridge`, rather than fixed delays.
- Collisions tolerated, not prevented: the emulator defers its own spontaneous frames, the
  library's retries and event copies absorb the rest.
- `restart` refused (`ERR`) while it would be invisible to the library: until the module has
  announced once since its last start (a counter above 1, until protocol 5).
- `writes` and `commands` capped at 32 entries each, with a `dropped` count.
- Value conversions mirror the library's; the Slider is 8-bit; `turn` sends no event.
- The client mounts the sources (`mount_local`), keeps the raw-REPL session open and filters
  lines by prefix.
- The new suite has its own skip rule; other hardware tests are unchanged.

## Left to the builder

- Exact default ids per kind, event repeat spacing (checked against jacdac-c), and the file
  layout inside `tests/jacdac_emulator/`.
- How the `Bus` subclass hooks the frame dispatch (overriding `_scan` or a small refactor of
  `Bus` that keeps its behaviour and its tests).
- A `make` target (`make test-jacdac-emulated PORT=… EMULATOR_PORT=…`) and a short README for
  the bench wiring.
