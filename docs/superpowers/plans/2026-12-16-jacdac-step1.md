# Jacdac step 1 (MicroPython: bus, bases, Light Sensor, RGB Ring) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `jacdac` MicroPython library, not frozen and shipped as `.mpy` files, with which a
student writes `from jacdac import RgbRing, LightSensor` and drives the two kit modules tested on
the bench.

**Architecture:** Flat modules in `lib/jacdac/`: `jacdac.py` (frame codec, `Bus`, `Service`,
`Module`, lazy loading of the module files), `jacdac_native.py` (viper CRC and frame splitting,
with plain-Python fallbacks in `jacdac.py`), one file per kit module. Mock tests run the whole
library on CPython against a simulated Jacdac line; bench tests run it on the V1c. The CI
compiles the `.mpy` files with the firmware's own `mpy-cross` and the release attaches them.

**Tech Stack:** MicroPython 1.29 (`micropython-steami` fork), pytest on CPython 3.10+, ruff
0.17.6, GitHub Actions, `mpy-cross` built from the fork.

**Spec:** `docs/superpowers/specs/2026-12-15-jacdac-design.md` (approved 2026-12-16). Read it
first; this plan argues from it and does not repeat its reasons.

**Out of this plan** (later plans): the other kit A modules and `choose()` (it comes with the
Keycap Button), Arduino, samples, blocks and the editor's `.mpy` copy, wiki pages and the try
button, kit B.

## Global Constraints

- Repo: `steamicc/micropython-steami-lib`, issue https://github.com/steamicc/micropython-steami-lib/issues/770.
  Work in a worktree on branch `feat/jacdac-step1`, never in the shared clone.
- Commits: English, `feat(jacdac): Capitalised description with final period.`, header ≤ 78
  chars, no attribution line, no `[skip ci]`, no `!` nor `BREAKING CHANGE`.
- `lib/jacdac/.not-frozen` contains: `Shipped as .mpy files with each release, not frozen (5 KB of firmware left).`
- The package does not import `steami` nor any other driver of `lib/`.
- Physical layer: UART(1) at 1 000 000 baud, 8N1, `rxbuf=4096`; TX pin `JACDAC_DATA_TX`, RX pin
  `JACDAC_DATA_RX`, alternate function `Pin.AF7_USART1`. TX is `ALT_OPEN_DRAIN` + `PULL_UP` at
  rest, `ALT` push-pull while sending. Each frame: break, 60 µs, bytes, wait for transmission
  complete, **final break of 12 µs** (TX as `OUT` low for 12 µs, then high), back to open drain.
- Frame: crc16 LE, size, flags (0x01 command, 0x02 ack requested, 0x04 identifier is service
  class), device id (8 bytes), packets (size, service index, command u16 LE, payload padded to 4
  bytes). CRC-16-CCITT, poly 0x1021, init 0xFFFF, over bytes 2 to 12 + size.
- Indexes: control service 0, broadcast 0x3D, ACK 0x3F. Register get 0x1000|reg, set 0x2000|reg.
  Event command 0x8000 | (counter & 0x7F) << 8 | code.
- Messages: `[STeaMi] <who>: <detail> (Jxx)`, English. J01 missing module, J02 several modules of
  the kind, J03 native code not loadable. Each printed once per object (J03 once per import).
- Missing module: reads return `nan`, actions do nothing, no exception reaches the student.
  Methods taking numbers ignore the call when a value (colour tuples included) is `nan`.
- RGB ring: default brightness about 10 %, LED current cap shared between bound LED modules
  (budget about 60 mA, value from Task 1). `fill()` and `clear()` immediate, `set_pixel()`
  buffered until `show()`.
- Size budget: `jacdac.mpy` + `jacdac_native.mpy` ≤ 4096 bytes; each module `.mpy` ≤ 1536 bytes.
- `.mpy`: built by the `mpy-cross` of the fork at the commit the firmware is built from;
  `jacdac_native.py` with `-O3 -march=armv7emsp`, every other file with `-O3` and no `-march`
  (bytecode only, loads on any firmware with `.mpy` major version 6).
- Board rule: every bench step needs a "free" from each live session and is done with the
  maintainer; give the board back under `battery_status.bin`; never leave the ring lit.

## Review Focus

1. **A frame split between two polls** (UART buffer read while a frame is still arriving): the
   tail is kept and decoded at the next poll, not dropped. Test in Task 3.
2. **The board's own echo** (it receives every byte it sends): its own command frames to a device
   carry that device's id; they must never be taken for a report, an announce or an ACK. Test in
   Tasks 3 and 4 (the fake line echoes by default).
3. **Line noise** (bytes between frames, a bad CRC, a size byte pointing past the buffer): the
   decoder skips and resyncs, never raises, and keeps the buffer bounded. Test in Task 3.
4. **A module unplugged during a get or a set**: the call returns within its timeout × retries,
   gives `nan`/`False`, prints J01 once, and the next call does not wait again. Test in Task 5.
5. **Colours and percentages out of range** (negative, above 255 or 100, floats): clamped and
   rounded, never an exception or a byte overflow in the payload. Test in Task 7.

---

## File structure

| File | Responsibility |
| --- | --- |
| `lib/jacdac/jacdac.py` | Constants, `crc16`/`frame_end` fallbacks and native selection, `pack_frame`, `iter_packets`, `Device`, `Bus`, `get_bus`, `Service`, `Module`, `devices()`, `_say`, lazy `__getattr__` |
| `lib/jacdac/jacdac_native.py` | `crc16`, `frame_end` in viper |
| `lib/jacdac/jacdac_lightsensor.py` | `LightLevelService`, `LightSensor` |
| `lib/jacdac/jacdac_rgbring.py` | `LedService`, `RgbRing`, shared LED budget |
| `lib/jacdac/.not-frozen`, `README.md`, `package.json`, `examples/*.py` | Packaging and docs |
| `tests/fake_machine/jacdac_line.py` | `FakeClock`, `FakeUart`, `FakeTxPin`, `FakeJacdacDevice`, `FakeLine`, `load_jacdac()`, `cleanup_jacdac()` |
| `tests/test_jacdac_frames_mock.py` | Codec, native/fallback equivalence, J03 |
| `tests/test_jacdac_bus_mock.py` | Sending, decoding, device table, get/set/ack, events |
| `tests/test_jacdac_module_mock.py` | Binding rules, messages, `devices()`, lazy loading |
| `tests/test_jacdac_lightsensor_mock.py`, `tests/test_jacdac_rgbring_mock.py` | Module classes |
| `tests/test_jacdac_hardware.py` | Bench tests (`@pytest.mark.hardware`) |
| `scripts/build_jacdac_mpy.py`, `tests/test_build_jacdac_mpy_mock.py` | `.mpy` build, checks, zip |
| `Makefile`, `.github/workflows/firmware.yml`, `.github/workflows/release.yml`, `commitlint.config.js` | Build target, CI, release assets, `jacdac` scope |

---

### Task 1: Bench pre-checks (before the code relies on them)

Spec, "Tests": the broadcast `services` command and `max_power` are checked on the bench first.
Uses the prototype `~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/jd.py` (ring
`943aa9036cc36b98`, light sensor `e031165675cb77ef`), not the library.

**Files:**
- Create: `~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/t10_services.py`, `t11_max_power.py`
- Modify: `docs/superpowers/specs/2026-12-15-jacdac-design.md` (new section "Bench results")

- [ ] **Step 1: Ask every live session for the board** (`ListAgents`, `SendMessage`), wait for each "free".
- [ ] **Step 2: Fast start.** `t10_services.py`: drain the bus 1 s, wait for a silent gap of at
  least 5 ms after an announce, then send a broadcast frame (flags 0x05, device id = control
  service class 0 as 8 LE bytes, packet service index 0x3D, command 0x0000, no payload) and log
  the time of each announce received in the next 600 ms.
  Run: `mpremote mount . run t10_services.py`.
  Pass: both devices announce within 50 ms → `DISCOVERY_MS = 50`; otherwise `DISCOVERY_MS = 600`.
- [ ] **Step 3: max_power.** `t11_max_power.py`: set ring register 0x07 (u16 LE) to 60, read it
  back, then all pixels white `(255, 255, 255)` at brightness 255 for 3 s, then off and
  brightness back to its previous value. The maintainer reads the USB meter during the 3 s (or
  the BQ27441 current on battery). Repeat with `max_power` = 200.
  Pass: readback 60 and a measured current clearly lower than with 200 → the cap is enforced by
  the register. Otherwise record `BRIGHTNESS_CAP` (u0.8) such that full white stays under 60 mA.
- [ ] **Step 4: Give the board back** (flash `battery_status.bin`, check volume, no `FAIL.TXT`,
  serial output at 115200), tell the sessions.
- [ ] **Step 5: Record** `DISCOVERY_MS`, the currents, and either "register honoured" or
  `BRIGHTNESS_CAP` in a "Bench results" section of the spec, then commit:
  `docs: Record the Jacdac bench pre-checks.`

---

### Task 2: Frame codec and native functions

**Files:**
- Create: `lib/jacdac/jacdac.py`, `lib/jacdac/jacdac_native.py`, `lib/jacdac/.not-frozen`,
  `tests/fake_machine/jacdac_line.py` (only `load_jacdac`, `cleanup_jacdac` for now),
  `tests/test_jacdac_frames_mock.py`
- Modify: `commitlint.config.js` (add `jacdac` to the scopes)

**Interfaces:**
- Produces, in `jacdac`:
  - `crc16(buf, start: int, end: int) -> int`
  - `frame_end(buf, start: int, n: int) -> int`: end index of a valid frame starting at
    `start` in `buf[:n]`, or -1 (size byte < 4, frame past `n`, or CRC mismatch)
  - `pack_frame(device_id: bytes, flags: int, service_index: int, command: int, payload: bytes = b"") -> bytes`
  - `iter_packets(buf, start: int, end: int)` yields `(flags: int, device_id: bytes, service_index: int, command: int, payload: bytes)`
  - `NATIVE: bool` (True when `jacdac_native` loaded)
  - constants `CMD_FLAG = 0x01`, `ACK_FLAG = 0x02`, `CLASS_FLAG = 0x04`, `CONTROL = 0`,
    `BROADCAST = 0x3D`, `ACK_INDEX = 0x3F`, `GET = 0x1000`, `SET = 0x2000`, `NAN = float("nan")`
  - `_say(who: str, detail: str, code: str) -> None`
- Produces, in `tests/fake_machine/jacdac_line.py`: `load_jacdac(native: bool = True) -> module`
  (puts `lib/jacdac` on `sys.path`, installs fake `machine` and `micropython_stub`, imports
  `jacdac` fresh; with `native=False`, makes `import jacdac_native` raise `ValueError("incompatible .mpy file")`),
  `cleanup_jacdac() -> None`.

The bench capture `sniff2.txt` gives two real announces (hex, the leading `00` is a break byte):
```
RING  = "2bb90c00943aa9036cc36b98080000003f070200f0d40916"
LIGHT = "11990c00e031165675cb77ef080000001f0300001c9adc17"
```

- [ ] **Step 1: Write the failing tests** in `tests/test_jacdac_frames_mock.py`:

```python
def test_crc_of_bench_announces_mock(jd):
    for hexa in (RING, LIGHT):
        f = bytes.fromhex(hexa)
        assert jd.crc16(f, 2, len(f)) == f[0] | f[1] << 8

def test_frame_end_finds_frames_in_noise_mock(jd):
    buf = b"\x00\xff" + bytes.fromhex(RING) + b"\x00" + bytes.fromhex(LIGHT)
    assert jd.frame_end(buf, 2, len(buf)) == 2 + 24
    assert jd.frame_end(buf, 0, len(buf)) == -1
    assert jd.frame_end(buf, 2, len(buf) - 30) == -1          # cut frame

def test_iter_packets_decodes_announce_mock(jd):
    f = bytes.fromhex(RING)
    [(flags, dev, srv, cmd, payload)] = list(jd.iter_packets(f, 0, len(f)))
    assert (flags, dev.hex(), srv, cmd) == (0, "943aa9036cc36b98", 0, 0)
    assert payload == bytes.fromhex("3f070200f0d40916")

def test_pack_frame_round_trip_mock(jd):
    f = jd.pack_frame(bytes.fromhex("943aa9036cc36b98"), jd.CMD_FLAG, 1, 0x2002, bytes(24))
    assert jd.frame_end(f, 0, len(f)) == len(f) == 12 + 4 + 24
    assert list(jd.iter_packets(f, 0, len(f)))[0][2:4] == (1, 0x2002)
    g = jd.pack_frame(bytes(8), jd.CMD_FLAG, 1, 0x2001, b"\x20")   # payload padded to 4
    assert len(g) == 12 + 4 + 4 and g[2] == 8

def test_native_and_fallback_agree_mock():
    # load once with native=True, once with native=False; compare crc16 and frame_end on the
    # bench frames and on 200 random buffers (random.Random(770)) of 0..80 bytes
    ...

def test_fallback_prints_j03_once_mock(capsys):
    jd = load_jacdac(native=False)
    assert jd.NATIVE is False
    assert capsys.readouterr().out.count("(J03)") == 1
```
(`jd` is a fixture: `load_jacdac()` then `cleanup_jacdac()`.)

- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_frames_mock.py -v` → FAIL (`No module named 'jacdac'`).
- [ ] **Step 3: Implement** the codec in `jacdac.py` from the Global Constraints. The import of
  the native functions:

```python
try:
    from jacdac_native import crc16, frame_end
    NATIVE = True
except ImportError:
    NATIVE = False      # plain-Python versions below, defined under this name
except ValueError:      # "incompatible .mpy file": firmware of another MicroPython version
    NATIVE = False
    _say("Jacdac", "native code not loadable, update the firmware for speed", "J03")
```
  `jacdac_native.py` holds the same two functions with `@micropython.viper` and `ptr8` (see
  `tests/fake_machine/micropython_stub.py` for what the stub supports on CPython). Add
  `.not-frozen` with the exact text of the Global Constraints, and `"jacdac"` to the scope list
  of `commitlint.config.js`.
- [ ] **Step 4: Run the tests.** Same command → PASS. Then `make lint` → no error.
- [ ] **Step 5: Commit** `feat(jacdac): Add the Jacdac frame codec and its viper functions.`

---

### Task 3: Bus transport and device table

**Files:**
- Modify: `lib/jacdac/jacdac.py`, `tests/fake_machine/jacdac_line.py`
- Create: `tests/test_jacdac_bus_mock.py`

**Interfaces:**
- Consumes: Task 2 codec.
- Produces, in `jacdac`:
  - `class Device`: `id: bytes`, `services: tuple[int, ...]` (service class of index 1, 2, …),
    `restarts: int` (`flags & 0x0F` of the last announce), `seen: int` (ms),
    `index_of(service_class: int) -> int` (service index, or -1)
  - `class Bus(uart, tx, clock=None)`: `send(device_id, service_index, command, payload=b"", flags=CMD_FLAG) -> None`,
    `broadcast(service_class, command, payload=b"") -> None`, `poll() -> None`,
    `devices() -> list[Device]` (sorted by id), `start() -> None` (broadcast the control
    `services` command, then poll for `DISCOVERY_MS`)
  - constants `DISCOVERY_MS` (from Task 1), `GONE_MS = 2000`
- Produces, in `jacdac_line`: `FakeClock` (`ticks_ms()`, `sleep_ms(ms)`, `sleep_us(us)` advance
  `now`), `FakeUart` (`read()`, `any()`, `write(b)`, `sendbreak()`, `txdone()`, records a
  `log` of calls), `FakeTxPin` (records `init`/`value` calls in the same `log`),
  `FakeJacdacDevice(id_hex, services, registers=None, restarts=1)`, `FakeLine(clock)` with
  `plug(device)`, `unplug(device)`, `announce_all()`, `inject(raw: bytes)`, echoing every
  written frame back to the UART and answering per the devices.
  `load_jacdac()` patches `jacdac.ticks_ms`, `ticks_diff`, `sleep_ms`, `sleep_us` with the clock.

- [ ] **Step 1: Write the failing tests:**
  - `test_send_drives_the_line_in_order_mock`: one `send` gives, in `log`: TX init `ALT`
    push-pull, `sendbreak`, sleep ≥ 50 µs and ≤ 189 µs, `write(frame)`, `txdone` until True, TX
    init `OUT` value 0, sleep 12 µs, TX value 1, TX init `ALT_OPEN_DRAIN` + `PULL_UP`.
  - `test_poll_fills_the_table_from_bench_announces_mock`: inject `00` + RING + `00` + LIGHT →
    two devices, ring services `(0x1609d4f0,)`, light `(0x17dc9a1c,)`, both `restarts == 15`.
  - `test_frame_split_across_polls_is_kept_mock` (Review Focus 1): inject the first 10 bytes of
    RING, poll, inject the rest, poll → ring in the table.
  - `test_noise_and_bad_crc_are_skipped_mock` (Review Focus 3): inject 500 random bytes, a
    RING with one byte flipped, then LIGHT → only the light sensor; no exception; the internal
    buffer stays ≤ 4096 bytes after 10 000 random bytes.
  - `test_own_echo_is_not_an_announce_mock` (Review Focus 2): `send` a command with service
    index 0 and command 0 to an unknown id → the table stays empty.
  - `test_power_shutdown_frame_is_ignored_mock` (spec "Power"): inject the 16 bytes
    `15 59 04 05 5A C9 A4 1F AA AA AA AA 00 3D 80 00` then LIGHT → only the light sensor in the
    table, nothing raised, nothing sent.
  - `test_device_gone_after_2_s_mock`: plug, poll, advance the clock 2 001 ms with no announce,
    poll → table empty.
  - `test_start_broadcasts_services_and_waits_mock`: `start()` writes one frame with flags
    0x05, device id 8 zero bytes, service index 0x3D, command 0, and the fake devices that
    answer it are in the table after `start()` returns; the clock advanced by `DISCOVERY_MS`.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_bus_mock.py -v` → FAIL.
- [ ] **Step 3: Implement** `Device` and `Bus`. `poll()` reads all pending bytes into a
  `bytearray`, scans with `frame_end`, decodes with `iter_packets`, updates the table on
  announces (service 0, command 0, report flag, payload: u16 flags, u8, u8, then u32 classes),
  drops devices unseen for `GONE_MS`, keeps an undecoded tail of at most 300 bytes. Before
  `send`, if `uart.any()` the line is busy: `poll()` and wait; collision back-off is the
  builder's choice (spec "Left to the builder"). Use `ticks_diff` for every time comparison.
- [ ] **Step 4: Run the tests** → PASS; `make lint` clean.
- [ ] **Step 5: Commit** `feat(jacdac): Add the Jacdac bus and its device table.`

---

### Task 4: Registers, acknowledgements and events

**Files:**
- Modify: `lib/jacdac/jacdac.py`, `tests/fake_machine/jacdac_line.py`, `tests/test_jacdac_bus_mock.py`

**Interfaces:**
- Produces, on `Bus`:
  - `get(device: Device, service_index: int, reg: int, timeout_ms: int = 30, retries: int = 2) -> bytes | None`
  - `set(device: Device, service_index: int, reg: int, payload: bytes, retries: int = 2) -> bool`
    (frame with `CMD_FLAG | ACK_FLAG`; True when the device answers with service index
    `ACK_INDEX` and command = crc16 of the sent frame)
  - `command(device: Device, service_index: int, cmd: int, payload: bytes = b"") -> None`
  - `subscribe(device_id: bytes, service_index: int, handler) -> None` / `unsubscribe(device_id, service_index) -> None`;
    `handler(code: int, payload: bytes)` is called once per event counter value.
- Produces, on `FakeJacdacDevice`: answers gets from `registers` (dict reg → bytes), records
  sets in `writes` and ACKs them if `acks=True`, `emit(service_index, code, payload=b"", repeats=3)`.

- [ ] **Step 1: Write the failing tests:**
  - `test_get_returns_the_report_mock`: light sensor with `registers={0x101: b"\x00\x80"}` →
    `get(dev, 1, 0x101) == b"\x00\x80"`.
  - `test_get_ignores_own_echo_mock` (Review Focus 2): a device that never answers → `None`
    (the echoed command frame, same id and command, must not count as the report).
  - `test_get_times_out_within_budget_mock`: no answer → `None`, clock advanced ≤ 30 × 3 ms.
  - `test_set_waits_for_ack_and_retries_mock`: device ACKs only the 2nd try → `True`, two frames
    sent; never ACKs → `False` after 3 frames.
  - `test_event_counted_once_mock`: `emit` with `repeats=3`, poll → handler called once; a
    second event with the next counter → called again.
  - `test_events_of_unsubscribed_devices_are_dropped_mock`.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_bus_mock.py -v` → new tests FAIL.
- [ ] **Step 3: Implement.** A report matches a pending get when flags lack `CMD_FLAG`, the id,
  the service index and the command `GET | reg` match. Events: command bit 0x8000 on a report;
  counter `(cmd >> 8) & 0x7F`, code `cmd & 0xFF`; remember the last counter per (id, index).
- [ ] **Step 4: Run the tests** → PASS; `make lint` clean.
- [ ] **Step 5: Commit** `feat(jacdac): Add register access, acks and events to the bus.`

---

### Task 5: Service and Module bases, binding, messages, lazy loading

**Files:**
- Modify: `lib/jacdac/jacdac.py`
- Create: `tests/test_jacdac_module_mock.py`

**Interfaces:**
- Consumes: Tasks 3 and 4.
- Produces, in `jacdac`:
  - `get_bus() -> Bus`: one shared instance; the first call builds the UART and pins of the
    Global Constraints, calls `start()`, then `start_background()` (soft `Timer` scheduling
    `poll` every ~20 ms, or `UART.irq(UART.IRQ_RXIDLE)`: builder's choice after measuring both,
    spec "Background listening"). Tests set `jacdac._bus` to a `Bus` on the fake line instead.
  - `class Service(bus, device: Device, index: int)`: `CLASS = 0`, `get(reg) -> bytes | None`,
    `set(reg, payload) -> bool`, `command(cmd, payload=b"") -> None`
  - `class Module(number: int = 0)`: class attributes `_SERVICES = ()` (Service subclasses),
    `_EXCLUDES = ()` (service classes the device must not have), `_NAME = "module"` (used in
    messages); methods `is_connected() -> bool`, `identify() -> None` (control command 0x81),
    `device_id() -> str | None` (hex), `_bind() -> bool`, `_configure() -> None` (no-op),
    `_unbound() -> None` (no-op hook for subclasses), attribute `_services: list[Service]`
  - `Bus.claim(module) -> Device | None`, `Bus.release(module) -> None`
  - `devices() -> list[tuple[str, str]]`: (id hex, name) per device, printed one per line;
    the name comes from the product identifier (control register 0x181, u32, read once per
    device and cached) and a table of the kit modules (spec "Discovery", "Names"), plus
    946180442 "RGB Ring" for the Microsoft Research ring of the bench; unknown → the number and
    the service classes in hex. A device that does not answer 0x181 (the bench Rotary Button
    did not within 80 ms once) is retried at the next `devices()` call, not cached as unknown.
  - `has_nan(*values) -> bool` (True if any value, or any item of a tuple value, is `nan`)
  - module `__getattr__(name)`: `_MODULES = {"LightSensor": "jacdac_lightsensor", "RgbRing": "jacdac_rgbring"}`,
    same pattern as `lib/steami/steami/__init__.py:46`.

Binding rules, all from the spec "Binding a module" and "Several identical modules":
candidates are the devices having every `_SERVICES[i].CLASS` and none of `_EXCLUDES`, sorted by
id; the first binding takes candidate `number` if no other object holds it, else the first free
one; a bound object keeps its device while it is in the table; a lost object takes the first
free candidate; two objects of the same class and number share the device; on a new binding or a
restart (`restarts` lower than recorded) `_configure()` runs.

- [ ] **Step 1: Write the failing tests** (a test `DemoModule(Module)` with
  `_SERVICES = (DemoService,)`, `DemoService.CLASS = 0x17dc9a1c`, `_NAME = "Demo"`):
  - `test_missing_module_prints_j01_once_mock` (Review Focus 4): no device → `is_connected()`
    False three times, one `(J01)` line `[STeaMi] Demo: not on the Jacdac bus (J01)`, and the
    second and third calls do not advance the clock.
  - `test_unplugged_during_get_mock` (Review Focus 4): bound, then the device stops answering
    and stops announcing → a read helper returns `None` within 90 ms, after `GONE_MS`
    `is_connected()` is False without waiting.
  - `test_numbers_pick_devices_sorted_by_id_mock`: two light sensors `aa…` and `bb…`;
    `DemoModule(1).device_id()` starts with `bb`, `DemoModule(0)` with `aa`.
  - `test_binding_is_durable_mock`: object 1 bound to `bb`; unplug `aa` → object 1 still `bb`.
  - `test_lost_object_takes_a_free_one_mock`: objects 0 and 1 bound; unplug `aa`, plug `cc` →
    object 0 binds `cc`; plug `aa` back while `cc` is there → object 0 stays on `cc`.
  - `test_same_number_same_device_mock`.
  - `test_j02_when_several_of_the_kind_mock`: one object, two devices → one `(J02)` line naming
    the id used and `DemoModule(1)`.
  - `test_restart_reconfigures_mock`: device announces `restarts=3`, then `restarts=1` →
    `_configure` called twice.
  - `test_exclusion_mock`: a device with the button and rotary encoder classes is not taken by a
    module with `_EXCLUDES = (ROTARY_ENCODER_CLASS,)`.
  - `test_devices_names_mock`: a device whose register 0x181 is 973683863 is listed as
    `"Light Sensor"`; an unknown one with its number.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_module_mock.py -v` → FAIL.
- [ ] **Step 3: Implement.** `_bind()` follows the skeleton of the spec ("Binding a module").
  The bus keeps holders as device id → `(class, number)`.
- [ ] **Step 4: Run the tests** → PASS; `make lint` clean.
- [ ] **Step 5: Commit** `feat(jacdac): Add the Module and Service bases and module binding.`

---

### Task 6: Light Sensor

**Files:**
- Create: `lib/jacdac/jacdac_lightsensor.py`, `tests/test_jacdac_lightsensor_mock.py`

**Interfaces:**
- Consumes: `Service`, `Module`, `NAN` (`float("nan")`) from `jacdac`.
- Produces: `LightLevelService(Service)`: `CLASS = 0x17dc9a1c`, `light_level() -> float`
  (register 0x101, u0.16, as percent 0 to 100, `nan` on no answer).
  `LightSensor(Module)`: `_NAME = "Light sensor"`, `light_level() -> float`.

- [ ] **Step 1: Write the failing tests:** register 0x101 = `b"\x00\x80"` → `50.0` within 0.01;
  `b"\xff\xff"` → `100.0`; no device → `math.isnan(...)` and one J01; `from jacdac import LightSensor` works.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_lightsensor_mock.py -v` → FAIL.
- [ ] **Step 3: Implement** (one-line module method, as in the spec's `Slider` example).
- [ ] **Step 4: Run the tests** → PASS; `make lint` clean.
- [ ] **Step 5: Commit** `feat(jacdac): Add the Light Sensor module.`

---

### Task 7: RGB Ring

**Files:**
- Create: `lib/jacdac/jacdac_rgbring.py`, `tests/test_jacdac_rgbring_mock.py`

**Interfaces:**
- Consumes: `Service`, `Module`, `has_nan` from `jacdac`.
- Produces: `LedService(Service)`: `CLASS = 0x1609d4f0`, registers pixels 0x02, brightness 0x01
  (u0.8), num_pixels 0x182 (u16, read once per binding), max_power 0x07 (u16 mA).
  `RgbRing(Module)`: `_NAME = "RGB ring"`, `fill(color)`, `set_pixel(i: int, color)`,
  `show()`, `clear()`, `set_brightness(percent)`, `num_pixels() -> int`.
  Module constants `DEFAULT_BRIGHTNESS = 26` (u0.8, ~10 %), `LED_BUDGET_MA = 60` (or the value
  from Task 1), and `BRIGHTNESS_CAP` only if Task 1 found `max_power` ignored.

Decision of this plan (not in the spec): `num_pixels()` returns `0` when the ring is missing,
not `nan`, so that `range(ring.num_pixels())` stays valid.

- [ ] **Step 1: Write the failing tests** (8-pixel fake ring that ACKs):
  - `test_binding_writes_safe_defaults_mock`: first call → sets brightness 26 and max_power 60.
  - `test_fill_and_clear_are_immediate_mock`: `fill((0, 0, 255))` → one pixels write of
    `bytes([0, 0, 255] * 8)`; `clear()` → `bytes(24)`.
  - `test_set_pixel_waits_for_show_mock`: three `set_pixel` → no pixels write; `show()` → one
    write with those pixels and the rest of the buffer.
  - `test_nan_arguments_are_ignored_mock`: `fill((0, 0, float("nan")))`,
    `set_pixel(1, (nan, 0, 0))`, `set_brightness(nan)` → no write, no exception.
  - `test_values_are_clamped_mock` (Review Focus 5): `fill((-5, 300, 127.6))` → `bytes([0, 255, 128] * 8)`;
    `set_brightness(150)` → 255; `set_brightness(-1)` → 0; `set_pixel(99, (1, 1, 1))` ignored.
  - `test_budget_is_shared_mock`: two rings bound → each gets max_power 30; unplug one → the
    other gets 60 again at its next call.
  - `test_missing_ring_does_nothing_mock`: no device → `fill` silent apart from one J01,
    `num_pixels() == 0`.
  - `test_restart_rewrites_defaults_mock`.
  - `test_lazy_loading_mock`: `jacdac_rgbring` is absent from `sys.modules` until the first
    access to `jacdac.RgbRing`.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_jacdac_rgbring_mock.py -v` → FAIL.
- [ ] **Step 3: Implement.** The LED budget lives in `jacdac_rgbring` as a list of bound rings;
  `_configure()` and `_unbound()` update it and rewrite max_power to each bound ring.
- [ ] **Step 4: Run the tests** → PASS; `make lint` clean; `make test-mock` → all PASS.
- [ ] **Step 5: Commit** `feat(jacdac): Add the RGB Ring module.`

---

### Task 8: `.mpy` build, CI and release assets

**Files:**
- Create: `scripts/build_jacdac_mpy.py`, `tests/test_build_jacdac_mpy_mock.py`, `lib/jacdac/package.json`
- Modify: `Makefile` (target `jacdac-mpy`), `.github/workflows/firmware.yml`, `.github/workflows/release.yml`

**Interfaces:**
- Produces, in `scripts/build_jacdac_mpy.py`:
  - `mpy_arch(data: bytes) -> int` (`data[2] >> 2`; 0 = bytecode only, 7 = armv7emsp)
  - `check(files: dict[str, bytes]) -> list[str]` (problems: wrong header `M`/6, arch ≠ 0 on a
    bytecode file, arch ≠ 7 on `jacdac_native.mpy`, budgets of the Global Constraints)
  - `main(argv) -> int`: `--mpy-cross PATH --src lib/jacdac --out DIR --version vX.Y.Z`;
    compiles every `lib/jacdac/*.py` (not `examples/`), runs `check`, prints a size table,
    writes `DIR/jacdac-mpy-<version>.zip` (flat `.mpy` files); exit 1 on any problem.
- Makefile: `jacdac-mpy: $(MPY_DIR)` runs `$(MAKE) -C $(MPY_DIR)/mpy-cross` then the script
  with `--mpy-cross $(MPY_DIR)/mpy-cross/build/mpy-cross --out .build/jacdac-mpy --version $(or $(VERSION),dev)`.

- [ ] **Step 1: Write the failing tests** on synthetic headers: `mpy_arch(b"M\x06\x00\x1f") == 0`,
  `mpy_arch(b"M\x06\x1f\x1f") == 7` (arch 7 << 2 | sub-version 3); `check` reports a 4 097-byte
  `jacdac.mpy`+`jacdac_native.mpy`, a 1 537-byte module, a bytecode file with arch 7, a native
  file with arch 0; accepts a valid set.
- [ ] **Step 2: Run and see them fail.** `python -m pytest tests/test_build_jacdac_mpy_mock.py -v` → FAIL.
- [ ] **Step 3: Implement** the script; add the Makefile target.
- [ ] **Step 4: Run** `make jacdac-mpy` locally (clones the fork into `.build/` if absent) →
  table printed, exit 0, zip present. Check the real `jacdac_native.mpy` has arch 7 and the
  others 0; if `mpy-cross` gives another arch number for `-march=armv7emsp`, fix the constant
  from `py/persistentcode.h` of the fork, not the check.
- [ ] **Step 5: CI.** `firmware.yml`: after "Build MicroPython firmware", a step
  `make jacdac-mpy VERSION=v0.0.0` (same `if:` as the build). `release.yml`, job
  `micropython-firmware`: after the firmware build, `make jacdac-mpy VERSION=$VERSION`, then
  `sha256sum` of the two firmware files, the zip and each `.mpy` into `SHA256SUMS`, and upload
  the zip, each `.mpy` and `SHA256SUMS` with the firmware (`gh release upload … --clobber`).
  Run `python -m pytest tests/test_release_workflow_mock.py -v` → PASS.
- [ ] **Step 6: mip.** `lib/jacdac/package.json` lists each `.mpy` with the URL
  `https://github.com/steamicc/micropython-steami-lib/releases/latest/download/<file>.mpy`, so
  `mpremote mip install github:steamicc/micropython-steami-lib/lib/jacdac` needs no edit per
  release (closes "How package.json follows each release" of the spec). A mock test checks
  that it names exactly the `.py` files of `lib/jacdac` with `.mpy`.
- [ ] **Step 7: Commit** `ci(jacdac): Build the Jacdac .mpy files with the firmware.`
  (scope `ci` if commitlint refuses `ci(jacdac)`: then `ci: Build the Jacdac .mpy files …`).

---

### Task 9: Examples, README, bench tests and measurements

**Files:**
- Create: `lib/jacdac/README.md`, `lib/jacdac/examples/light_sensor.py`,
  `lib/jacdac/examples/rgb_ring.py`, `lib/jacdac/examples/light_to_ring.py`,
  `tests/test_jacdac_hardware.py`

**Interfaces:**
- Consumes: the whole package; `MpremoteBridge.run_raw_script(script, mount_dir=lib/jacdac)`
  (`tests/runner/mpremote_bridge.py`).

- [ ] **Step 1: Examples and README.** `light_sensor.py` prints `light_level()` every 500 ms;
  `rgb_ring.py` fills red, green, blue 1 s each then `clear()`; `light_to_ring.py` sets the blue
  level from the light level, and clears on exit (the LED never stays lit). README: install
  (`mip`, Thonny by hand, Vittascience), the two classes, the messages J01 to J03, the power
  warning of the spec. Run `make test-examples` → PASS.
- [ ] **Step 2: Bench tests** in `tests/test_jacdac_hardware.py` (`@pytest.mark.hardware`), each
  ending with the ring cleared: discovery finds both bench devices; `light_level()` between 0
  and 100; ring `num_pixels() == 8`; native and fallback `crc16`/`frame_end` agree on the board
  over 100 random buffers; `is_connected()` turns False within `GONE_MS` + 100 ms when the
  maintainer unplugs the sensor (manual step, prompt printed).
- [ ] **Step 3: Run on the board**, after the "free" of every session:
  `make micropython-firmware` is not needed (not frozen); `python -m pytest tests/test_jacdac_hardware.py --port /dev/ttyACM0 -v -s` → PASS.
- [ ] **Step 4: Measurements for the pull request** (spec "Anti-goals", "Distribution", "Memory
  cost"), with the `.mpy` files copied to `/flash`:
  - CPU share of the background listening with the 6 kit A modules plugged in series (all on
    the bench since 2026-12-16, scan in `essais/essais-jacdac-2026-12-15/scan-2026-12-16.txt`;
    target < 5 %), measured as the loss of iterations of a busy loop;
  - frame rate of a reference screen animation with and without Jacdac (within 10 %);
  - free heap after `import jacdac` + one module, against the same program without Jacdac;
  - the same light sensor and ring check on a bench V1b, after checking the B1 schematic.
- [ ] **Step 5: Give the board back** under `battery_status.bin`, tell the sessions.
- [ ] **Step 6: Record** the heap figure in the spec ("Distribution"), commit
  `docs(jacdac): Add the Jacdac README, examples and bench tests.`, open the pull request
  (references issue #770, measurements in the body, no attribution line).
