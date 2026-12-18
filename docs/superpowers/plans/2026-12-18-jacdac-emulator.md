# Jacdac module emulator (project 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A bench V1b plays KittenBot kit A modules on the tested board's Jacdac line, driven
from the PC by a text protocol, and a hardware scenario suite checks `lib/jacdac` against it.

**Architecture:** A module model shared by the PC fake line and the board; a command core
(`Emulator`) that turns command lines and received packets into answers and frames to send,
testable on CPython; a thin board loop (`EmulatorBus`, a `jacdac.Bus` subclass, plus `run()`);
a PC client over mpremote's `SerialTransport`; a streaming `MpremoteBridge` mode for the `SYNC`
handshake; the scenario suite.

**Tech Stack:** MicroPython (stm32 port, STeaMi firmware), CPython 3 with pytest 9.2.0, mpremote
1.29 (`SerialTransport`, `mount_local`), ruff 0.17.6.

**Spec:** `docs/superpowers/specs/2026-12-18-jacdac-emulator-design.md`
(issue https://github.com/steamicc/micropython-steami-lib/issues/786).

## Global Constraints

- Draft https://github.com/steamicc/micropython-steami-lib/pull/785 (#784, still open and may
  change or be dropped) touches `lib/jacdac/jacdac.py` and `tests/fake_machine/jacdac_line.py`.
  Do not depend on its content: branch from the latest `origin/main`, and before starting ask
  the session « Banc d'essai V1c » where #785 stands; if it merged meanwhile, rebase. The
  scenario waits (over 50 ms after a value change) are harmless with or without a reply cache.
- `lib/jacdac` is not modified by this plan. The emulator subclasses `Bus`; it reuses
  `pack_frame`, `frame_end`, `iter_packets`, `Bus._write`, `Bus.poll`, never the client side.
- Code under `tests/jacdac_emulator/` runs on CPython and on MicroPython: no `dataclasses`,
  `typing`, `pathlib`, `enum`; no slices with a negative step; no `time.strftime`; no allocation
  of several KB per loop turn.
- Protocol exactly as the spec's "Control protocol" table; `hello` answers
  `{"protocol": 1, "impl": "micropython"}`; first line `READY {"protocol": 1}`.
- Answer lines start with `OK ` or `ERR `; nothing else the emulator prints may start so.
- Every existing mock test passes unchanged (`FakeJacdacDevice` keeps its constructor and
  attributes: `id`, `services`, `registers`, `restarts`, `answers_services`, `acks`, `silent`,
  `ack_after`, `writes`, `commands`, `counter`, `last_announce`, `attempts`).
- English in code, comments and commits. Commits: Conventional Commits, scope `jacdac` or
  `tests`, sentence case, final period, header ≤ 78 characters, no attribution lines, never
  `[skip ci]`. Branch `test/jacdac-emulator-impl`, one PR referencing #786.
- `make ci` green before pushing; ruff 0.17.6 (`uv tool`).
- Bench: every live session's "libre" before touching a board; the cable between the boards has
  its 5 V wire cut; both boards given back under `battery_status`.

## Review Focus

1. A command arriving in pieces, or ending in `\r\n` (pyserial clients, Windows): the line is
   assembled and `\r` stripped. Test in Task 2.
2. A malformed command (unknown kind, bad id, missing or non-numeric argument): `ERR`, the loop
   keeps running; an exception inside a command never ends `run()`. Tests in Tasks 2 and 3.
3. Garbage or a bad CRC between board frames: skipped, counted in `bad_crc`, the next good frame
   is answered. Test in Task 3.
4. `reset` then `plug` again: default ids start again from order 01, so a scenario gets the
   same ids whatever ran before. Test in Task 2.
5. `stop()` then `start()` in one session (one emulator fixture failing and restarting): the
   second start reaches `READY`. Test in Task 4.

---

### Task 1: Shared module model

**Files:**
- Create: `tests/jacdac_emulator/__init__.py` (empty), `tests/jacdac_emulator/jacdac_model.py`
- Modify: `tests/fake_machine/jacdac_line.py` (`FakeJacdacDevice` built on the model)
- Test: `tests/test_jacdac_model_mock.py`

**Interfaces:**
- Produces, in `jacdac_model.py`:
  - `KINDS`: dict kind name → `(number, services tuple, product id, default registers dict)`,
    with the spec's "Module model" table (keycap 1, rotary 2, slider 3, light 4, magnet 5,
    ring 6; ring `0x182` = 8 pixels, brightness `0x001`, pixels `0x002` = 24 zero bytes,
    max_power `0x007`).
  - `class ModuleModel(device_id: bytes, services, registers=None, restarts=1,
    answers_services=False, acks=True, product=None)` with the attributes listed in Global
    Constraints, plus:
    - `announce_payload() -> bytes` (restart counter in the low 4 bits, then the classes);
    - `climb()`: restart counter + 1, staying at 15;
    - `handle(flags: int, device_id: bytes, index: int, command: int, payload: bytes,
      crc: int) -> list[(index, command, payload)]`: the packets to answer, with
      `FakeJacdacDevice.handle`'s current rules (get, set with ack `(0x3F, crc, b"")`,
      commands recorded, broadcasts with the `0xAA` mark, `silent`, `ack_after`);
    - `event(index: int, code: int, payload=b"") -> (index, command, payload)`: counter 1 to
      127 then 1.
  - `make_module(kind: str, device_id: bytes) -> ModuleModel` with `kind` set, defaults copied.
- `FakeJacdacDevice(ModuleModel)` keeps `announce()`, `handle(data)` and `event()` returning
  frames built by the PC `frame()`.

- [ ] **Step 1: Write the failing tests** in `tests/test_jacdac_model_mock.py`:
  `test_announce_payload_carries_restarts_and_classes` (rotary: `payload[0] & 0x0F == 1`,
  classes `0x10FA29C9, 0x1473A263` in order); `test_climb_stops_at_15`;
  `test_get_answers_known_register_only`; `test_set_stores_and_acks_with_crc`
  (`(0x3F, crc, b"")` only when flags has `0x02`); `test_event_counter_wraps_to_1`
  (128th event has counter 1); `test_make_module_ring_defaults` (`registers[(1, 0x182)] ==
  b"\x08\x00"`, `registers[(0, 0x181)]` = product 924243657 packed `<I`);
  `test_frames_without_command_flag_are_ignored`.
- [ ] **Step 2: Run** `python -m pytest tests/test_jacdac_model_mock.py -v`: FAIL (no module).
- [ ] **Step 3: Implement** `jacdac_model.py`, then rebase `FakeJacdacDevice` on it.
- [ ] **Step 4: Run** `python -m pytest tests/ -k "jacdac" -v`: all pass, old mock tests
  unchanged.
- [ ] **Step 5: Commit** `test(jacdac): Share the module model of the fake line.`

### Task 2: Command core

**Files:**
- Create: `tests/jacdac_emulator/emulator_core.py`
- Test: `tests/test_jacdac_emulator_core_mock.py`

**Interfaces:**
- Consumes: `make_module`, `ModuleModel` (Task 1).
- Produces `class Emulator(impl="micropython")`:
  - `execute(line: str, now_ms: int) -> str`: one command line (trailing `\r`/`\n` stripped),
    returns `"OK " + json` or `"ERR " + message`; catches every exception into `ERR`.
  - `receive(flags, device_id, packets: list[(index, command, payload)], crc: int, now_ms)`:
    a whole frame from the line; counts `frames`, `gets`, `sets`, `commands` for `stats`;
    queues the answers.
  - `due(now_ms: int) -> list[(device_id, index, command, payload)]`: queued answers first,
    then announces due (each module every 500 ms from its plug time; `climb()` after each),
    event copies due (3 copies, 20 ms apart), delayed `after` actions run. Returns packets; the
    caller frames them (flags `0x00`).
  - `bad_crc(n=1)`: adds to the `stats` counter.
  - `LineReader`: `feed(data: str) -> list[str]` complete lines, keeps the remainder.
- Default id: `bytes.fromhex("ee%02x00000000000000%02x" % (kind number, order))`, the order
  counted per kind from 1 and restarted by `reset`.
- `restart` answers `ERR restart not visible yet` while the module's counter is 1.
- `state` and `stats` contents, the 32-entry caps and `dropped`, and the value conversions:
  exactly as the spec.

- [ ] **Step 1: Write the failing tests**: one test per command of the protocol table
  (`hello`, `reset`, `plug`, `unplug`/`replug`, `restart`, `press`/`release`, `click 3`,
  `turn`, `level` on slider/light/magnet with the spec's conversions, `magnet in/out`,
  `mute get/ack/none`, `state`, `stats`, `after`), plus Review Focus 1, 2 and 4:
  `test_line_reader_assembles_pieces_and_strips_cr` (`feed("pl")`, `feed("ug keycap\r\n")` →
  `["plug keycap"]`); `test_malformed_commands_answer_err` (`plug lamp`, `press zz`,
  `turn <id> x`, empty line each start with `"ERR "`); `test_reset_restarts_default_ids`
  (`plug keycap` twice → `...01`, `...02`; `reset`; `plug keycap` → `...01` again). Timing tests
  drive `due()` with explicit `now_ms` values: `click` gives down copies at 0/20/40 ms and up
  copies at 50/70/90 ms; announces at plug time and every 500 ms.
- [ ] **Step 2: Run** `python -m pytest tests/test_jacdac_emulator_core_mock.py -v`: FAIL.
- [ ] **Step 3: Implement** `emulator_core.py` (json via `json` module, present on both).
- [ ] **Step 4: Run** the same command: PASS.
- [ ] **Step 5: Commit** `test(jacdac): Add the command core of the module emulator.`

### Task 3: Board loop, checked on a fake wire

**Files:**
- Create: `tests/jacdac_emulator/jacdac_emulator.py`
- Modify: `tests/fake_machine/jacdac_line.py` (add `FakeWire`)
- Test: `tests/test_jacdac_emulator_wire_mock.py`

**Interfaces:**
- Consumes: `Emulator`, `LineReader` (Task 2); `jacdac.Bus`, `pack_frame`, `frame_end`,
  `iter_packets`, `CMD_FLAG`.
- Produces:
  - `class EmulatorBus(Bus)`: `__init__(uart, tx, tx_complete, emulator)`; overrides `_scan`
    with the same buffer handling as `Bus._scan` (pending frame, `_KEEP` trimming) but hands
    each whole frame to `emulator.receive(...)` with its CRC, and counts a CRC failure (size
    4..240, all bytes present, `frame_end < 0`) with `emulator.bad_crc()`. It never sends from
    inside `_scan`: answers wait in the emulator's queue.
  - `step(bus, emulator, reader_data: str, now_ms) -> list[str]`: one loop turn: `bus.poll()`;
    send `emulator.due(now_ms)` with `bus._write(pack_frame(...))`, but only when no byte
    arrived during the last 2 ms (`uart.any()` and the time of the last read); execute the
    complete lines; returns the answer lines to print.
  - `run()`: board setup as `jacdac.get_bus()` (UART 1 at 1 000 000, `rxbuf=4096`,
    `timeout=0`, the two pins, `USART1_ISR.TC`), no timer; prints `READY {"protocol": 1}`;
    loops on `step()` with `select.poll` on `sys.stdin` (no blocking read); prints each answer.
  - In `jacdac_line.py`: `FakeWire(clock)` with `.uart_a`/`.tx_a`, `.uart_b`/`.tx_b`: a write
    on either UART reaches both `rx` (each frame after a `0x00` break byte); `.on_tick`
    callables run at each clock tick.
- [ ] **Step 1: Write the failing tests**: on one `FakeClock`, the library `Bus` on side A, an
  `EmulatorBus` on side B whose `step()` runs on each tick:
  `test_library_discovers_emulated_modules` (plug keycap, rotary, ring → `bus.devices()` ids and
  classes); `test_get_and_set_round_trip` (`level` slider 50 → `Slider().position()` within
  0.5; `RgbRing().fill((0, 0, 255))` → `state` writes pixels and brightness 26);
  `test_click_is_counted` (`KeycapButton().get_presses() == 3` after `click <id> 3`);
  `test_restart_is_seen` (ring brightness written again after `restart`);
  `test_unplug_then_replug` (`is_connected()` false after `GONE_MS` + 300 ms, true after
  `replug`); `test_bad_frames_are_counted_and_skipped` (Review Focus 3: garbage and a frame with
  a broken CRC injected on the wire, `stats` shows `bad_crc >= 1`, the next get is answered);
  `test_exception_in_a_command_keeps_the_loop` (a command that raises inside `execute`, then
  `hello` answers).
- [ ] **Step 2: Run** `python -m pytest tests/test_jacdac_emulator_wire_mock.py -v`: FAIL.
- [ ] **Step 3: Implement** `jacdac_emulator.py` and `FakeWire`.
- [ ] **Step 4: Run** `python -m pytest tests/ -k jacdac -v`: PASS.
- [ ] **Step 5: Commit** `test(jacdac): Run the module emulator on the Jacdac line.`

### Task 4: PC client

**Files:**
- Create: `tests/runner/jacdac_emulator.py`
- Test: `tests/test_jacdac_emulator_client_mock.py`

**Interfaces:**
- Consumes: the protocol (`READY`, `OK`, `ERR`, `hello`).
- Produces `class JacdacEmulator(port, transport_factory=None)` (default: mpremote
  `SerialTransport(port, baudrate=115200)`), `EmulatorError(Exception)`:
  - `start(timeout=20.0)`: sends `hello`; if an `OK` with `impl` `arduino` comes back within
    0.5 s, done (project 2). Otherwise builds a temporary folder with `lib/jacdac/jacdac.py`
    and `tests/jacdac_emulator/*.py`, `enter_raw_repl()`, `mount_local(folder)`,
    `exec_raw_no_follow("import jacdac_emulator\njacdac_emulator.run()")`, then reads lines
    (through the transport's serial, so mount requests are served) until `READY`.
  - `command(line: str, timeout=1.0) -> dict`; raises `EmulatorError` on `ERR` (message
    kept) or timeout; ignores lines without the prefixes.
  - Helpers formatting commands only: `reset()`, `plug(kind, device_id=None) -> str`,
    `unplug(id)`, `replug(id)`, `restart(id)`, `press(id)`, `release(id)`, `click(id, n=1)`,
    `turn(id, clicks) -> int`, `level(id, percent)`, `magnet(id, inside: bool)`,
    `mute(id, what)`, `state(id) -> dict`, `stats() -> dict`, `after(ms, line)`.
  - `stop()`: Ctrl-C, `umount_local()`, closes the port.
- [ ] **Step 1: Write the failing tests** with a fake transport (scripted serial lines):
  `test_start_waits_for_ready_and_ignores_banner`; `test_start_skips_upload_for_arduino`;
  `test_command_returns_json`; `test_err_raises_with_message`;
  `test_timeout_raises`; `test_stop_then_start_again_reaches_ready` (Review Focus 5).
- [ ] **Step 2: Run** `python -m pytest tests/test_jacdac_emulator_client_mock.py -v`: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the same command: PASS.
- [ ] **Step 5: Commit** `test(jacdac): Add the PC client of the module emulator.`

### Task 5: Streaming runs and the emulator option

**Files:**
- Modify: `tests/runner/mpremote_bridge.py`, `tests/conftest.py`
- Test: `tests/test_mpremote_bridge_stream_mock.py`

**Interfaces:**
- Produces:
  - `MpremoteBridge.run_raw_script_streaming(script, on_line, mount_dir=None, timeout=60)`:
    same command line as `_run` but with `subprocess.Popen`; calls `on_line(line)` for each
    output line as it arrives (the `Local directory` line excluded), returns the JSON of the
    last line as `run_raw_script` does; raises `RuntimeError` on a non-zero exit or timeout.
  - `--emulator-port` option; session fixture `jacdac_emulator` (starts, yields, stops);
    the global skip rule unchanged.
- [ ] **Step 1: Write the failing tests** with `subprocess.Popen` monkeypatched:
  `test_lines_reach_the_callback_in_order` (`SYNC a`, `x`, then the JSON);
  `test_result_is_the_last_json_line`; `test_non_zero_exit_raises`.
- [ ] **Step 2: Run**: FAIL. **Step 3: Implement.** **Step 4: Run**: PASS, and
  `python -m pytest tests/ -k "not hardware" -q` unchanged.
- [ ] **Step 5: Commit** `test: Stream the output of board scripts for handshakes.`

### Task 6: Scenario suite, make target, README

**Files:**
- Create: `tests/test_jacdac_emulated_hardware.py`, `tests/jacdac_emulator/README.md`
- Modify: `Makefile` (target `test-jacdac-emulated`)

**Interfaces:**
- Consumes: `jacdac_emulator` fixture (Task 5), `JacdacEmulator` helpers (Task 4),
  `run_raw_script_streaming` (Task 5).
- Produces: `make test-jacdac-emulated PORT=<tested> EMULATOR_PORT=<V1b>`
  (`pytest tests/test_jacdac_emulated_hardware.py --port … --emulator-port … -v -s`).

- [ ] **Step 1: Write the suite**: module docstring with the limits (spec non-goals, #784,
  real-module run still required before a release); `pytestmark` hardware; a file-level skip
  unless both ports; each test starts with `reset`. One test per scenario of the spec's list
  (discovery, keycap, rotary, slider/light, magnet, ring, restart, unplug, two of a kind with
  `choose()`, faults, identify, traffic `stats` printed). Board scripts print `SYNC <name>`
  once bound; the test's `on_line` sends the emulator actions on that line. Waits: 1 s after
  each action batch; reading tests wait over 50 ms after a `level` (in case a reply cache lands, see #785);
  `restart` at least 1 s after `plug`.
- [ ] **Step 2: Run** `python -m pytest tests/test_jacdac_emulated_hardware.py -v`: every test
  skipped (no ports), and `make ci` green.
- [ ] **Step 3: Write** `tests/jacdac_emulator/README.md`: wiring (5 V wire cut, GND and data
  only, schematic page 14 references), ports by `/dev/serial/by-id/`, the make target, the
  protocol summary pointing to the spec, the limits.
- [ ] **Step 4: Commit** `test(jacdac): Add the Jacdac scenarios against the emulator.`

### Task 7: Bench run and PR

Needs the user for the cable and every live session's "libre".

- [ ] **Step 1:** Ask every live session for "libre" on the V1c and the chosen V1b; wait for
  each answer. Check the cable: 5 V wire cut (continuity test on the 5 V contact), GND and
  data continuous.
- [ ] **Step 2:** Flash the V1b with the current MicroPython firmware release
  (`steami-micropython-firmware-vX.Y.Z.bin`) and the V1c too if older; check the volume, no
  `FAIL.TXT`.
- [ ] **Step 3:** Run `make test-jacdac-emulated PORT=… EMULATOR_PORT=…` three times. Expected:
  all pass each time; record the `stats` lines and any flaky test (none expected).
- [ ] **Step 4:** Give both boards back under `battery_status` (volume back, no `FAIL.TXT`,
  serial output at 115200); tell the sessions.
- [ ] **Step 5:** `make ci`, push `test/jacdac-emulator-impl`, open the PR ("Closes #786" only
  if the user wants the issue closed by it; otherwise "Part of #786"), with the bench results
  and the limits. Merge once reviewed, CI green and `MERGEABLE`; tell the sessions.
