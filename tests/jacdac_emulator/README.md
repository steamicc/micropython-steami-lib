# Jacdac module emulator

A second STeaMi board (the emulator, running MicroPython) plays the modules of the KittenBot
Jacdac kit A (Keycap Button, Rotary Button, Slider, Light Sensor, Magnet Sensor, RGB Ring) and
kit B (Env Sensor, Accelerometer, Relay, Haptic Output, Servo, RGB Strip, Power), and the
modules of the Climate Action Kit, on the Jacdac line of the board
under test. The PC drives the emulator with text commands over
USB serial and checks what `lib/jacdac` does on the tested board.

Files:

- `emulator_core.py`, `jacdac_model.py`: the command interpreter and the module model (they
  also run on the PC, against a fake line, in the mock tests).
- `jacdac_emulator.py`: the program of the emulator board.
- `../runner/jacdac_emulator.py`: the PC client (`JacdacEmulator`).
- `../test_jacdac_emulated_hardware.py`: the scenario suite.

Design: `docs/superpowers/specs/2026-12-18-jacdac-emulator-design.md`.

## Limits

- The emulator follows the **Jacdac specification**, with the values read on a real kit A
  (product ids, registers and their defaults, announce flags and period, copies of an event,
  button hold events, readings sent after a write of `streaming_samples`), not the KittenBot
  firmware. The real modules restart under board traffic
  ([micropython-steami-lib#784](https://github.com/steamicc/micropython-steami-lib/issues/784));
  the emulator does not.
- A run on real modules (`tests/test_jacdac_hardware.py` and the bench protocol of #784)
  **stays required before each release of `lib/jacdac`**. The emulator suite does not
  replace it.
- It does not run in CI (no runner has boards). It is run by hand on the bench.
- The copies of an event were read on the Rotary Button and are the same for every module here.
- Not measured on the kit: the variant of the Light Sensor (no answer here), and what a module
  does with another `streaming_interval` (one reading every 102 ms here, whatever its value).
- The `0x180` register of the ring (actual brightness) copies its brightness: the power cap is
  not modelled.
- It checks behaviour, not speed or the physical layer timing.
- Kit B: the services, the product ids, the sleep of the two sensors, the axes and the gesture
  codes of the Accelerometer were read on the modules. Neither a servo nor an LED strip was
  plugged in then: their registers follow the specification, and the strip only runs the light
  program `RgbStrip` sends. The limits of the Servo, 0 and 180 degrees, were read on the module
  later, without a servo: its angle register gives 0 after -30 or -45, and 180 after 181, 200 or
  360. The shutdown broadcasts of the Power module are not sent. As the real one, the Env Sensor
  tells "initializing" until a reading is asked. The Ultrasonic Sensor
  is emulated as a module that works: the real one goes silent on a STeaMi, for a reason still
  unknown ([micropython-steami-lib#866](https://github.com/steamicc/micropython-steami-lib/issues/866)),
  and the emulator does not show that. Its sleep is an assumption.
- Restarts: a module announces at once after `restart <id>`, and `<ms>` later after
  `restart <id> <ms>`. That delay is what the test asks, not a time read on a kit. Two
  `restart` less than 523 ms apart make the module announce the counter 1 twice. Asleep after a
  restart, the Env Sensor and the Sonar Sensor are silent, as the real ones; the Moisture Sensor
  answers zeros, as the real one, so the scenario of the zero given for a measure plays on it.
- Climate Action Kit: the services, the sleep and the first registers are those read on the real
  modules ([micropython-steami-lib#883](https://github.com/steamicc/micropython-steami-lib/issues/883)).
  The Solar Sensor does not sleep. The Line Sensor only tells dark or bright: `line` takes any
  percentage, and gives 100 from 50, else 0. Not known: the time the sensors take to wake (100 ms
  here). Not played: the jumps of the Sonar Sensor, and the 16.5 m it gave for about half a second
  after it was plugged in.
- pH Sensor: no real module was tried. Its sleep and its 100 ms are assumptions.

## Wiring

Join the two boards with a Jacdac cable between their Jacdac connectors, with the **5 V wire
cut**: only GND and data are joined. Each board is powered by its own USB cable.

On the schematics (page 14, indices B1 and C, identical Jacdac block), TX (PB6) and RX (PB7)
are joined through R48 and R49 (0 ohm), then R47 (220 ohm), FB2 and C42 to the connectors, so
each board receives every frame it sends. `5V_JD_PWR` comes from an always-on boost converter
through a Schottky diode (D25, page 5): with the 5 V wire kept, two converters would be
joined. Both TX pins are open drain with a pull-up at rest, so the two pull-ups simply sit in
parallel.

The ports are found by board serial number, never guessed (`ttyACM` numbers change at each
plug):

```sh
ls -l /dev/serial/by-id/
```

Bench rules, before touching either board (flash, `mpremote`, serial port):

- Every live session working on the bench has answered "libre" (free), each one explicitly.
  Silence is not an agreement.
- The emulator board runs the current MicroPython firmware release.
- Only the emulator cable is on the Jacdac line of the tested board: the suite stops if it sees
  a foreign device (any id not starting with `ee`).
- Both boards are given back under the `battery_status` firmware, then checked: the `STeaMi`
  volume is back, there is no `FAIL.TXT`, and serial output arrives at 115200 baud.

## Running the suite

```sh
make test-jacdac-emulated PORT=/dev/serial/by-id/<tested board> \
    EMULATOR_PORT=/dev/serial/by-id/<emulator board>
```

This runs `pytest tests/test_jacdac_emulated_hardware.py --port $PORT --emulator-port
$EMULATOR_PORT -v -s`. The file is skipped unless both ports are given. The emulator program
is uploaded by mounting a temporary folder at the start of the session and stopped at its end.

The scenarios of restarts announced late, or twice with the same counter, print the numbers
they judge on lines that start with `RAW`: keep the log of a run. They fail with "scenario
not played" when the timing did not give the announces they are about, which is not a verdict
on the library: run them again. For two restarts the suite sends the second one first, with
its delay (`after 400 restart <id>`), so a slow serial link brings them closer instead of
pushing the second past the next announce. `tests/test_jacdac_emulator_restart_mock.py`
plays the same scenarios on the PC, with no board.

### Testing another board

The emulator stays on a STeaMi. The tested board may be another one, or have the library installed:

| Setting | `make` | pytest | Default |
| --- | --- | --- | --- |
| Library already on the board, nothing mounted | `INSTALLED=1` | `--jacdac-installed` | sources of `lib/jacdac` mounted |
| Seconds for each script | `TIMEOUT=120` | `--jacdac-timeout 120` | 60 (30 for `test_jacdac_hardware.py`) |

The scenarios use no pin, no `steami` module and no USB volume. What still depends on the board:

- `mpremote` reaches it over its serial port, and a soft reset leaves the emulator running.
- The waits of the scripts (hundreds of ms) were chosen on a STeaMi. `TIMEOUT` does not change them.
- The scenarios wait with `sleep_ms()` and no call to the library: a port whose `background()`
  returns `False` fails the one on a mute module, until the library handles that case.
- The limits of the ring (60 mA, 30 mA for each of two rings) come from the 5 V of the STeaMi, and
  are the same on every board for now.
- In `tests/test_jacdac_hardware.py`, the comparison of the native code and the heap test read the
  port of the STeaMi: they are skipped on a board that runs another port.
- The bench rules above (firmware, volume, `battery_status`) are for STeaMi boards.
- The wiring: TX of the other board must be open drain or released between two frames, at 3.3 V.

The tested board script prints `SYNC <name>` once its objects are bound and subscribed; the
test sends the emulator its actions on that line, then the script waits and checks.

## Control protocol

Text over USB serial, one command per line, one answer per command (`OK <json>` or
`ERR <message>`). Commands: `hello`, `reset`, `plug <kind> [<id>]`, `unplug`, `replug`,
`restart <id> [<ms>]`, `press`, `release`, `click`, `turn`, `level`, `magnet`, `mute`, `state`, `stats`,
`after <ms> <command>`, for the kit B `climate`, `force`, `gesture`, `power`, and for the Sonar and
Ultrasonic Sensors `distance`, for the Line Sensor `line`, for the pH Sensor `ph`. Kinds: `keycap`, `rotary`, `slider`, `light`, `magnet`, `ring`, `env`,
`accelerometer`, `relay`, `haptic`, `servo`, `strip`, `power`, `moisture`, `solar`, `sonar`,
`ultrasonic`, `dial`, `touch`, `lights`, `line`, `ph`,
`breakout` (the Breakout Board: three servo outputs, then the relay of its pump). The
table, the answers and the value conversions are in the "Control protocol" section of the
design document above; that section is the contract (a change bumps `protocol`).

`restart <id>` starts a module again (counters and registers as new) and announces it at once.
`restart <id> <ms>` (protocol 6) sends that first announce `<ms>` later; meanwhile the module
answers and tells its events. A restart is refused (`ERR restart not visible yet`) until the
module has announced once since its last start: a second `restart` 400 ms after one is taken,
and the module then announces the counter 1 twice. During the delay `state` gives `restarts` 0;
a `replug` cuts what is left of it (the module announces at once), and an unplugged module
does not announce when it ends. The scenarios that need one or the other
ask the emulator first (`need_late_announce()`, `need_second_restart()` in the suite) and
skip, saying why, on an emulator that lacks it.

Writing to the board's serial port blocks (115200 baud), so the emulator sends its lines in
pieces of 32 characters, one per loop turn: it keeps answering gets while a large `state`
answer leaves (about 2 KB for a ring with many writes, hence about 0.2 s). The answers come
out whole and in the order of the commands. If errors repeat on every turn, the `LOG` lines
that do not fit in the queue are dropped. Building a large answer still takes one turn, not
measured on a board.

## Running the emulator by hand

```python
from tests.runner.jacdac_emulator import JacdacEmulator

emulator = JacdacEmulator("/dev/serial/by-id/<emulator board>")
emulator.start()  # uploads the program and waits for READY
key = emulator.plug("keycap")  # returns the device id
emulator.click(key, 3)
print(emulator.state(key))
print(emulator.stats())
emulator.stop()
```

Run it from the repository root (`python -m` or a shell started there). `command("<line>")`
sends any raw line and returns the decoded answer; `EmulatorError` is raised on `ERR`.
