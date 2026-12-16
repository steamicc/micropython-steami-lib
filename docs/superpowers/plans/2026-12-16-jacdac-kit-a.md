# Jacdac kit A completion (MicroPython: Keycap Button, Rotary Button, Slider, Magnet Sensor, choose) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The four kit A modules not yet in the `jacdac` MicroPython library, each tested on the
bench before it is added, and `choose()` to bind a button or a slider by touching it. With this
plan, kit A is complete in MicroPython, which unblocks the Arduino port (delivery step 2).

**Architecture:** One flat file per module, as in step 1: `jacdac_keycapbutton.py` (button
service, the button methods shared with the Rotary Button, `KeycapButton`),
`jacdac_rotarybutton.py`, `jacdac_slider.py`, `jacdac_magnetsensor.py`, and `jacdac_choose.py`
(loaded only by `choose()`). The bus already routes events by (device, service index) and drops
repeats (`Bus.subscribe`, `Bus._counters`); the modules subscribe on binding. The base
`jacdac.py` changes only to list the new classes in `_MODULES`.

**Tech Stack:** as step 1: MicroPython 1.29 (`micropython-steami` fork), pytest on CPython,
ruff 0.17.6, the `make jacdac-mpy` build and its size budgets.

**Spec:** `docs/superpowers/specs/2026-12-15-jacdac-design.md` (approved 2026-12-16), sections
Naming, Finding a module, Several identical modules (`choose()`), Missing module, Reading values,
Events, Tests, Delivery order. Step 1 plan: `docs/superpowers/plans/2026-12-16-jacdac-step1.md`.

**Out of this plan:** Arduino (delivery step 2, its own plan in arduino-steami-lib), samples,
blocks, wiki, kit B, the step 1 leftovers (V1b try, screen animation measurement, deferred
minors in `~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/registre-etape1.md`).

## Global Constraints

- Repo `steamicc/micropython-steami-lib`, branch `feat/jacdac-kit-a` in the worktree
  `~/sandbox/steamicc/worktrees/mpy-lib-jacdac-step1`; issue
  https://github.com/steamicc/micropython-steami-lib/issues/775, which refs
  https://github.com/steamicc/micropython-steami-lib/issues/770; one PR, one commit per task.
- Commits: English, `feat(jacdac): Capitalised description with final period.`, header ≤ 78
  chars, no attribution line, no `[skip ci]`, no `!` nor `BREAKING CHANGE`.
- Rule from the spec's delivery order: **a module class is committed only after its bench task
  passed** on the V1c with the real module.
- Size budgets (CI, `scripts/build_jacdac_mpy.py`): `jacdac.mpy` + `jacdac_native.mpy` ≤ 7,168
  bytes (6,502 today: 666 bytes left), each other `.mpy` ≤ 1,536 bytes.
- The package imports neither `steami` nor any other driver; drivers print only coded messages
  `[STeaMi] <who>: <detail> (Jxx)` (and the text given to `choose()`).
- Missing module: numbers → `NAN`, booleans → `False`, counts → `0`, one `J01` per object; no
  exception reaches the student.
- Board: tell the other sessions before using the V1c; give it back under `battery_status`
  (`~/sandbox/steami-completude/firmwares/battery_status.bin`), check the volume, no `FAIL.TXT`,
  serial output at 115200. Button presses and magnet moves on the bench are done by the
  maintainer: give the exact gesture sequence before starting a script that needs one.
- Service facts (microsoft/jacdac `services/*.md`):
  - button `0x1473A263`: reading 0x101 `pressure` u0.16; events down 0x01, up 0x02 (u32 ms
    held), hold 0x81 (u32 ms);
  - rotary encoder `0x10FA29C9`: reading 0x101 `position` i32 (clicks); 0x180 `clicks_per_turn`
    u16;
  - potentiometer `0x1F274746`: reading 0x101 `position` u0.16;
  - magnetic field level `0x12FE180F`: reading 0x101 `strength` i1.15 (−1 to 1); variant 0x107
    (1–3 analog, 4–6 digital); events active 0x01, inactive 0x02.
- Event command = `0x8000 | (counter & 0x7F) << 8 | code`; the bus hands `(code, payload)` to the
  handler once per counter value.

## Review Focus

1. A press shorter than the 50 ms background period, or made while the program sleeps, is still
   counted once (`was_pressed()` true once, `get_presses()` +1), and the module's repeats of the
   same event are not counted again.
2. A button that restarts or is unplugged and plugged back keeps no stale subscription: presses
   on a button the object no longer holds are not counted, and presses on the new one are.
3. Two Keycap Buttons and two `choose()` calls: the second call never returns the button the
   first one took, even if the student presses the first button again.
4. `choose()` while no free module of the kind is on the bus prints the reminder about every 5 s
   and, with `timeout_ms`, gives back an object that stays missing (no `J01` loop, no exception).
5. Magnet Sensor before any `active`/`inactive` event: `is_detected()` follows the reading, not a
   stale `False`.

---

### Task 1: Bench capture of the four modules

**Files:**
- Create: `~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/k1_kit_a.py`, its trace
  `k1_kit_a-2026-12-16.txt` (outside the repo)
- Modify: `docs/superpowers/specs/2026-12-15-jacdac-design.md` (Bench results)

**Interfaces:**
- Produces: the measured facts the module tasks use (event codes and payloads actually sent,
  value ranges, magnet variant, whether `identify` blinks each module).

- [ ] **Step 1: Write `k1_kit_a.py`.** It imports the released library (`get_bus`, `Device`),
  lists the devices, then for each of Keycap, Rotary, Slider, Magnet: reads reading 0x101 (and
  0x180 on the rotary encoder, 0x107 on the magnet), subscribes a handler that prints
  `(device, index, code, payload hex, ticks_ms)` for every event, and sends `identify` once.
  Then it listens for 40 s and prints the readings every 500 ms.
- [ ] **Step 2: Run it on the board** (firmware v0.73.0 and `mip install` from the release) with
  this gesture sequence given to the maintainer first: Keycap short press, long press (2 s);
  Rotary one turn clockwise, one counter-clockwise, short press; Slider end to end; magnet
  towards the Magnet Sensor and away, both faces.
  Expected: down/up codes 0x01/0x02 on both buttons, hold 0x81 on the long press; rotary
  position changing by `clicks_per_turn` per turn (sign by direction); slider 0 to 65535; magnet
  strength and its events. Write any difference down as a `Ruling:` before Task 2.
- [ ] **Step 3: Record** the facts in the spec's Bench results (one bullet per module) and commit
  `docs: Record the Jacdac kit A bench capture.`

### Task 2: Keycap Button

**Files:**
- Create: `lib/jacdac/jacdac_keycapbutton.py`, `lib/jacdac/examples/keycap_button.py`,
  `tests/test_jacdac_keycapbutton_mock.py`
- Modify: `lib/jacdac/jacdac.py` (`_MODULES`), `lib/jacdac/package.json`,
  `tests/fake_machine/jacdac_line.py` (`MODULES`), `tests/test_jacdac_hardware.py`,
  `lib/jacdac/README.md`

**Interfaces:**
- Consumes: `Bus.subscribe(device_id, index, handler)`, `Bus.unsubscribe(device_id, index)`,
  `Module._configure()`, `Module._unbound()`, `NAN`.
- Produces: `ButtonService` (`CLASS = 0x1473A263`, `pressure() -> float` 0–1 or `NAN`);
  `_Presses` mixin with `_listen(service)`, `is_pressed() -> bool`, `was_pressed() -> bool`,
  `was_released() -> bool`, `get_presses() -> int`; `KeycapButton(number=0)` with
  `_SERVICES = (ButtonService,)`, `_EXCLUDES = (0x10FA29C9,)`, `_NAME = "Keycap button"`.

- [ ] **Step 1: Write the failing tests** (fake line with a Keycap device: button service only).
  - `test_is_pressed_reads_the_pressure_mock`: pressure 0xFFFF → `True`; 0 → `False`.
  - `test_was_pressed_once_per_press_mock`: emit down (3 repeats, same counter) → `was_pressed()`
    `True` then `False`; `get_presses()` 1 then 0.
  - `test_press_while_sleeping_is_kept_mock`: emit down then up, advance the clock 2 s without an
    API call, the background poll runs → `was_pressed()` and `was_released()` both `True`.
  - `test_presses_stop_at_255_mock`: 300 down events with distinct counters → `get_presses()` 255.
  - `test_missing_button_mock`: no device → `is_pressed()`, `was_pressed()`, `was_released()`
    `False`, `get_presses()` 0, one `J01`.
  - `test_presses_follow_the_bound_button_mock`: two Keycaps, object bound to A, unplug A until it
    is gone, the object takes B → down on A (plugged back, now free) not counted, down on B counted.
  - `test_restart_keeps_listening_mock`: the device announces a lower restart counter → down
    after the restart is counted.
  - `test_rotary_button_is_not_a_keycap_mock`: only a Rotary Button on the bus → `KeycapButton()`
    is missing.
- [ ] **Step 2: Run them and see them fail.** `python -m pytest tests/test_jacdac_keycapbutton_mock.py -v`
  → FAIL (`No module named 'jacdac_keycapbutton'`).
- [ ] **Step 3: Implement.** The press state lives in the module object (so it survives a new
  binding), the service only reads `pressure`; `_configure` unsubscribes the previous
  (device, index) if any and subscribes the new one; `_unbound` unsubscribes. `is_pressed()`
  is `pressure() >= 0.5`. Counts stop at 255 as `steami.Buttons.get_presses()`.
- [ ] **Step 4: Run the Jacdac mock tests.** `python -m pytest tests/ -k jacdac -v` → PASS.
- [ ] **Step 5: Bench test** `test_keycap_button_hardware` (not pressed: `is_pressed()` False,
  `was_pressed()` False) and a manual script (`k2_keycap.py`, in the essais folder) run with the
  maintainer: three presses during a 3 s sleep → `get_presses()` 3.
- [ ] **Step 6: Size and lint.** `make jacdac-mpy` → module ≤ 1,536 bytes, base ≤ 7,168;
  `ruff check` and `ruff format --check` on the changed files only.
- [ ] **Step 7: Commit** `feat(jacdac): Add the Keycap Button.` (example: count presses, print
  them every second; README section).

### Task 3: Rotary Button

**Files:**
- Create: `lib/jacdac/jacdac_rotarybutton.py`, `lib/jacdac/examples/rotary_button.py`,
  `tests/test_jacdac_rotarybutton_mock.py`
- Modify: `jacdac.py` (`_MODULES`), `package.json`, `jacdac_line.py` (`MODULES`),
  `test_jacdac_hardware.py`, `README.md`

**Interfaces:**
- Consumes: `ButtonService`, `_Presses` from `jacdac_keycapbutton`.
- Produces: `RotaryEncoderService` (`CLASS = 0x10FA29C9`, `position() -> int` or `NAN`);
  `RotaryButton(number=0)` with `_SERVICES = (RotaryEncoderService, ButtonService)`,
  `position()` (clicks, signed, as the module counts them) and the `_Presses` methods.

- [ ] **Step 1: Failing tests:** `test_position_is_signed_clicks_mock` (i32 −3 → −3),
  `test_rotary_press_counted_mock`, `test_missing_rotary_mock` (`position()` nan, presses 0),
  `test_keycap_and_rotary_side_by_side_mock` (both on the bus: each object takes its own kind).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** (the button service is `self._services[1]`).
- [ ] **Step 4: Run the Jacdac mock tests** → PASS.
- [ ] **Step 5: Bench:** `test_rotary_button_hardware` (`position()` is an int, not pressed) and
  a manual turn: one turn clockwise changes `position()` by Task 1's `clicks_per_turn`.
- [ ] **Step 6: Size and lint** as Task 2.
- [ ] **Step 7: Commit** `feat(jacdac): Add the Rotary Button.`

### Task 4: Slider

**Files:**
- Create: `lib/jacdac/jacdac_slider.py`, `lib/jacdac/examples/slider.py`,
  `tests/test_jacdac_slider_mock.py`
- Modify: `jacdac.py` (`_MODULES`), `package.json`, `jacdac_line.py`, `test_jacdac_hardware.py`,
  `README.md`

**Interfaces:**
- Produces: `PotentiometerService` (`CLASS = 0x1F274746`, `position() -> float` 0–100 or `NAN`);
  `Slider(number=0)` with `position()`.

- [ ] **Step 1: Failing tests:** `test_position_percent_mock` (0 → 0, 0xFFFF → 100, 0x8000 → 50.0
  ± 0.01), `test_missing_slider_mock` (nan, one `J01`).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** (as `LightLevelService`).
- [ ] **Step 4: Run the Jacdac mock tests** → PASS.
- [ ] **Step 5: Bench:** `test_slider_hardware` (0 ≤ `position()` ≤ 100); manual: both ends give
  ≤ 2 and ≥ 98.
- [ ] **Step 6: Size and lint.**
- [ ] **Step 7: Commit** `feat(jacdac): Add the Slider.` (the example drives the ring's colour
  from the slider, as the spec's `Binding a module` example).

### Task 5: Magnet Sensor

**Files:**
- Create: `lib/jacdac/jacdac_magnetsensor.py`, `lib/jacdac/examples/magnet_sensor.py`,
  `tests/test_jacdac_magnetsensor_mock.py`
- Modify: `jacdac.py` (`_MODULES`), `package.json`, `jacdac_line.py`, `test_jacdac_hardware.py`,
  `README.md`

**Interfaces:**
- Produces: `MagneticFieldLevelService` (`CLASS = 0x12FE180F`, `strength() -> float` −1 to 1 or
  `NAN`); `MagnetSensor(number=0)` with `strength()` (0–100: absolute value × 100, as the spec's
  "percent 0 to 100"; polarity is not exposed), `is_detected() -> bool`, `was_detected() -> bool`.

- [ ] **Step 1: Failing tests:** `test_strength_percent_mock` (i1.15 −0x4000 → 50.0),
  `test_detected_follows_events_mock` (active → `is_detected()` True, `was_detected()` True once;
  inactive → False), `test_detected_before_any_event_mock` (no event yet, strength 0x7FFF →
  `is_detected()` True; 0 → False), `test_missing_magnet_mock` (nan, False, False, one `J01`).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.** Before the first event, `is_detected()` is `strength() >= 50`
  (designer's call; if Task 1 shows a digital variant, 0 or 100, the threshold still holds).
  State in the module object, subscription as in Task 2.
- [ ] **Step 4: Run the Jacdac mock tests** → PASS.
- [ ] **Step 5: Bench:** `test_magnet_sensor_hardware` (no magnet: `is_detected()` False,
  strength < 50); manual: magnet close → `was_detected()` True.
- [ ] **Step 6: Size and lint.**
- [ ] **Step 7: Commit** `feat(jacdac): Add the Magnet Sensor.`

### Task 6: choose()

**Files:**
- Create: `lib/jacdac/jacdac_choose.py`, `lib/jacdac/examples/two_buttons.py`,
  `tests/test_jacdac_choose_mock.py`
- Modify: `jacdac_keycapbutton.py`, `jacdac_rotarybutton.py`, `jacdac_slider.py` (a
  `choose` classmethod of one line each), `package.json`, `jacdac_line.py`,
  `test_jacdac_hardware.py`, `README.md`

**Interfaces:**
- Consumes: `Bus.claim`, `Bus._holders`, `Bus.subscribe`/`unsubscribe`, `Module._match`,
  `Module._bound_once`, the three module classes.
- Produces: `choose(cls, text, timeout_ms=None) -> Module` in `jacdac_choose.py`;
  `KeycapButton.choose(text, timeout_ms=None)`, `RotaryButton.choose(...)`,
  `Slider.choose(...)`, each `from jacdac_choose import choose; return choose(cls, text, timeout_ms)`.
  A gesture is a `down` event for the two buttons, a rotary position change for the Rotary
  Button, a slider position change of at least 10 points from its first reading (read every
  100 ms) for the Slider. Chosen objects get numbers −1, −2… per class (never a sorted pick) and
  `_bound_once = True`. Reminder message `J04`
  (`[STeaMi] Keycap button: no free one on the Jacdac bus (J04)`), every 5 s while no free
  module of the kind is present.

- [ ] **Step 1: Failing tests:**
  - `test_choose_prints_the_text_and_waits_for_a_press_mock`: two free Keycaps, press on B after
    1 s → returns an object bound to B; the text was printed once.
  - `test_choose_waits_even_with_one_module_mock`: one Keycap, no press for 3 s → still waiting
    (`timeout_ms=3000` returns unbound).
  - `test_second_choose_skips_the_taken_button_mock`: first `choose` takes A; second `choose`, press
    on A then on B → returns B.
  - `test_choose_reminds_every_5s_mock`: no Keycap, `timeout_ms=12000` → two `J04` lines.
  - `test_timed_out_object_stays_missing_mock`: after the timeout, a Keycap plugged in → the
    object stays missing (`is_connected()` False), one `J01` only.
  - `test_choose_slider_by_moving_it_mock` and `test_choose_rotary_by_turning_it_mock`.
  - `test_chosen_object_survives_a_restart_mock`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.** Temporary subscriptions are removed before `choose` returns; a timed
  out object gets an instance `_match` that matches nothing. No change to `jacdac.py` beyond
  `_MODULES` unless a test requires it (then record a `Ruling:` with the base size).
- [ ] **Step 4: Run the whole mock suite.** `python -m pytest tests/ -m "not hardware" -q`
  → all pass.
- [ ] **Step 5: Bench, with the maintainer:** `examples/two_buttons.py` with two Keycaps if the
  kit has two, otherwise Keycap + Rotary (left = Keycap, right = Rotary button, each by
  `choose`); presses print the right side.
- [ ] **Step 6: Size and lint.**
- [ ] **Step 7: Commit** `feat(jacdac): Bind a button or a slider by touching it.`

### Task 7: Measurements, review and PR

**Files:**
- Modify: spec Bench results (heap after `import jacdac` + `KeycapButton`, sizes, CPU share
  with the six modules bound and the buttons subscribed).

- [ ] **Step 1: Measure on the board** with `m1_mesures.py` adapted to bind all six modules:
  CPU share of the background listening (anti-goal < 5 %), heap, `.mpy` sizes.
- [ ] **Step 2: Whole mock suite and CI tests** → all pass; `make jacdac-mpy` within budgets.
- [ ] **Step 3: Final review** of the branch by a fresh reviewer (opus), fix pass for critical and
  important findings, minors in an issue.
- [ ] **Step 4: Give the board back** under `battery_status` and check it; tell the sessions.
- [ ] **Step 5: PR** referencing the new issue and #770, with the bench measurements.
