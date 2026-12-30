# STeaMi Board

Board detection and function classes for the STeaMi board.

The STeaMi exists in three hardware releases (V1a, V1b, V1c) whose environment
sensors differ: WSEN-HIDS, WSEN-PADS and APDS-9960 on V1a and V1b, BME280 on
V1c. Their screens differ too: a 128×128 grey SSD1327 on V1a and V1b, a
240×240 colour round GC9A01 on V1c. This package recognises the release and
gives seventeen function classes (`Temperature`, `Compass`, `Microphone`,
`Pad`, `UsbFile`, ...), the `Led`, a `Screen` and a BLE `Radio`, each of which
picks the right chip. A program written with it runs unchanged on every release.

It is the MicroPython counterpart of the Arduino library `steami_board`
(`SteamiTemperature`, `SteamiCompass`, ...), with the same names in snake_case
and without the `Steami` prefix on the function classes.

`steami.version.VERSION` holds the release of the library frozen into the
firmware (`"vX.Y.Z"`), or `"dev"` for a local build.

## Dependencies

The chip drivers are loaded only when a function needs them, and are the same
packages as when used alone:

* `daplink_bridge`, `steami_config` — board revision and calibrations
* `daplink_flash` — the file of the USB drive (`UsbFile`)
* `bme280`, `wsen-hids`, `wsen-pads`, `apds9960`, `vl53l1x`, `ism330dl`,
  `lis2mdl`, `bq27441`, `mcp23009e` — the chips
* `steami_screen`, `ssd1327`, `gc9a01` — the screen
* `im34dt05` — the microphone (with its C module `_im34dt05`)

The firmware freezes all of them, so `manifest.py` declares no `require()`.

## Quick start

```python
from time import sleep

from steami import Steami, Temperature

Steami.begin()  # optional: every function calls it when needed

temperature = Temperature()  # touches no hardware
if temperature.begin():
    print("Sensor:", temperature.chip())
else:
    print("No sensor:", temperature.error())

while True:
    print(temperature.read(), "C")
    sleep(1)
```

Loading is lazy: `from steami import Temperature` loads only `steami.board`,
`steami.const`, `steami.handle` and `steami.temperature`, plus the drivers the
function uses. A program only spends RAM on the functions it imports.

## Examples

| Example | Description |
| ------- | ----------- |
| `board_info.py` | Print the release, where it comes from, and the state of each chip |
| `temperature.py`, `humidity.py`, `pressure.py` | Environment sensors, on every release; `humidity.py` also prints the dew point |
| `distance.py`, `battery.py` | Distance in mm and battery charge, capacity, voltage, current, health, temperature and time left |
| `accelerometer.py`, `gyroscope.py`, `magnetometer.py` | Motion and magnetic field, as vectors |
| `orientation.py` | The face of the board that points down, and a free fall |
| `compass.py` | Heading and direction, with a calibration on MENU |
| `compass_calibration.py` | Calibrate the compass on A and save the calibration in the config zone (writes to the board) |
| `proximity.py` | Proximity gauge from the time-of-flight sensor and "near" under 100 mm, on every release |
| `light.py`, `color.py`, `gesture.py` | APDS-9960, V1a and V1b only |
| `buttons.py` | Presses (counted with `get_presses()`) and releases of the seven buttons |
| `led.py` | Light the RGB LED in each colour and their mixes, then blink it with `toggle()` |
| `pads.py` | Read a crocodile pad and drive another one with `Pad`, on the expander |
| `usb_file.py` | Append the temperature to TEMP.CSV on the USB drive every 10 s (writes to the board, see below) |
| `microphone.py` | Sound meter: the level in dB SPL of each 200 ms window |
| `radio.py` | Advertise a counter over BLE and print the STeaMi boards heard, with their counter and signal strength (run it on two boards) |
| `radio_messages.py` | Send messages between boards on A, print the ones received and show the last one on the screen, with the radio icon (run it on two boards) |

## API

Import names explicitly, for example `from steami import Temperature`:
loading is lazy, so `from steami import *` imports nothing.

Public names: `Steami`, `Release`, `Chip`, `Function`, `Status`, `Origin`,
`Vector` and the classes `Temperature`, `Humidity`, `Pressure`, `Distance`,
`Battery`, `Accelerometer`, `Gyroscope`, `Magnetometer`, `Compass`, `Light`,
`Proximity`, `Color`, `Gesture`, `Buttons`, `Pad`, `UsbFile`, `Led`,
`Screen` and `Radio`, and the
pad numbers `PAD_P24`, `PAD_P25`, `PAD_P28` and `PAD_P29`.

### Steami

`Steami` is one shared object, created when `steami.board` is imported.

#### Release

```python
Steami.begin()  # detect the release once, return it
Steami.begin("V1c")  # force it ("V1a", "V1b", "V1c"): no I2C traffic
Steami.release()  # Release.V1A, V1B, V1C, V1AB ("V1a/V1b") or UNKNOWN ("")
Steami.release_name()  # the release as text, "unknown" when it is not known
Steami.is_v1c()
Steami.is_v1ab()
Steami.origin()  # Origin.FORCED, CONFIG, PROBE or NONE
Steami.revision()  # the code read from the board config, or None if none
Steami.is_prototype()
Steami.schematic_index()  # units digit of a valid revision (0 = prototype), or None
Steami.has(Function.LIGHT)  # True when this release has the function
```

Each of these methods but `Steami.begin("V1c")` detects the release first
when it was not detected yet, as in Arduino: `Steami.revision()` called
first reads the board config.

`Release`, `Chip` and `Function` constants are strings equal to the Arduino
texts, so a constant and its text are interchangeable: `Release.V1C == "V1c"`.

Detection runs once, in this order, as in Arduino:

1. **Forced release**: `Steami.begin("V1c")`.
2. **Config zone**: the board revision stored in the DAPLink config zone (a
   probe checks first that the firmware has one, so old DAPLink firmwares do
   not hang). Revision codes are of the form 1xy where the release digit x is
   1, 2 or 3 (V1a, V1b, V1c), for example 131 is a V1c.
3. **I2C probing**: BME280 means V1c; WSEN-HIDS, WSEN-PADS or APDS-9960 means
   V1a/V1b (the probe cannot tell them apart). When the config zone was read
   but holds no revision, the banner says so, for example
   `[STeaMi] Board V1c (detected: BME280 at 0x76, no revision in the board config)`:
   writing `rev` with `steami_config` makes the board read its release from
   the zone. A board without a config zone keeps the shorter text.
4. Otherwise the release is unknown (E01) and the function classes try every
   candidate chip.

#### Shared resources and chips

```python
Steami.i2c()  # the internal I2C bus, created on first call (timeout: at least 600 ms)
Steami.config()  # a SteamiConfig, or None
Steami.claim(Chip.BME280)  # Status.OK, NOT_RESPONDING...
Steami.bme280()  # the shared driver, or None when it does not answer
# also wsen_hids(), wsen_pads(), apds9960(), vl53l1x(), ism330dl(),
# lis2mdl(), bq27441(), mcp23009e() and daplink_bridge()
Steami.daplink_flash()  # the shared DaplinkFlash on that bridge, or None
Steami.imp34dt05()  # the started microphone driver, or None when no sound comes in
Steami.calibrate(Chip.LIS2MDL)
Steami.calibrated(Chip.LIS2MDL)
Steami.display()  # the shared screen adapter of steami_screen, or None
```

Each driver is created once and shared by the classes that need it
(`Distance` and `Proximity` read the same VL53L1X driver); the
DAPLink bridge of `daplink_bridge()` is also the one that reads the config
zone. `print_info()` does not list the bridge. The
calibrations of the config zone are applied once per chip, on first use.
The raw infrared proximity count of the APDS-9960 (V1a and V1b) stays
available through its driver: `Steami.apds9960().proximity()`.

`Steami.display()` builds the screen of the release on first call, on `SPI(1)`
with the pins `CS_DISPLAY`, `DATA_COMMAND_DISPLAY` and `RST_DISPLAY`: an
`SSD1327Display` on V1a/V1b, a `GC9A01Display` on V1c. It returns `None` on an
unknown release, or when the frame does not fit in RAM; that case is tried
again on the next call. Once built, the adapter is kept until `Steami.end()`,
even if another release is forced.

#### Diagnostics

```python
Steami.print_info()  # the board line, one line per chip, then the screen line
Steami.set_logger(fn)  # messages go to fn(line); None silences them
Steami.last_error()  # the last message, even when it was not printed
Steami.end()  # stop the microphone, forget everything (release, drivers, messages, logger)
```

The screen line is `<chip> screen <state>`, as in Arduino: for example
`GC9A01 screen OK` on a V1c. The state is `not started` until the screen is
first used (`print_info()` does not start it), then `OK`, or `no memory` when
its frame did not fit in RAM. An unknown release has no screen line.

### Function classes

Every class has the same form. `begin()` is idempotent and returns `True` or
`False`; then `is_available()`, `status()`, `error()` and `chip()`. A read
before `begin()` calls `begin()`. Creating an instance touches no hardware. A
failed function is not retried until a reset. `Steami.end()` does not reset
function objects that already exist (as in Arduino): after `Steami.end()`,
create the function objects again.

| Class | Reads | Value when the function is missing |
|---|---|---|
| `Temperature` | `read()` in °C, `set_offset(c)` | `nan` |
| `Humidity` | `read()` in % RH, `dew_point()` in °C | `nan` |
| `Pressure` | `read()` in hPa, `altitude(sea_level_hpa=1013.25)` in m | `nan` |
| `Distance` | `read()` in mm, `cm()`; `set_fast()`, `True` once done; see [Fast distances](#fast-distances) | `-1`, `nan`, `False` |
| `Battery` | `percent()`, `capacity()` and `full_capacity()` in mAh (remaining and at full charge), `voltage()` in V, `current()` in mA, `is_charging()`, `health()` in %, `temperature()` in °C, `minutes_left()` | `0`, `0`, `nan`, `0`, `False`, `0`, `nan`, `-1` |
| `Accelerometer` | `read()` in g as a `Vector`, `x()`, `y()`, `z()`, `strength()`, `is_shaken(threshold_g=2)`, `is_falling(threshold_g=0.3)`, `orientation()` | `nan`, `False`, `False`, `""` |
| `Gyroscope` | `read()` in dps as a `Vector`, `x()`, `y()`, `z()` | `nan` |
| `Magnetometer` | `read()` in µT as a `Vector`, `x()`, `y()`, `z()`, `strength()`, `calibrate(seconds=12, save=False)` | `nan` |
| `Compass` | `heading()` in degrees, `heading_tilt_compensated()`, `direction()`, `set_declination(deg)`, `calibrate(seconds=12, save=False)` | `nan`, `""` |
| `Light` | `read()`, the raw clear count | `0` |
| `Proximity` | `read()`, 0 to 255, 255 minus the distance in mm (0 at 255 mm and beyond, and when no target is seen); `is_near(threshold_mm=100)` | `0`, `False` |
| `Color` | `read()` returns `(r, g, b)`, `red()`, `green()`, `blue()`; `rgb()`, the hue with the largest channel scaled to 255 (a `steami_screen` colour) | `(0, 0, 0)`, `0` |
| `Gesture` | `read(timeout_ms=0)` returns `Gesture.NONE`, `LEFT`, `RIGHT`, `UP`, `DOWN`, `NEAR` or `FAR`; `name(g)` | `Gesture.NONE` |
| `Buttons` | `is_pressed(b)`, `was_pressed(b)`, `was_released(b)`, `get_presses(b)`, `wait_for_press(timeout_ms=None)` | the D-pad stays released; A, B and MENU always work |
| `Pad` | `Pad(pad)`, then `set_input(pullup=True)`, `set_output()`, `read()` (0 or 1), `write(value)`; see [Pads on the expander](#pads-on-the-expander) | `0`; the other calls do nothing |
| `UsbFile` | `set_name(name, ext="CSV")`, `write_line(text)`, `clear()`, each `True` once done, `is_empty()`; see [File of the USB drive](#file-of-the-usb-drive) | `False` |
| `Microphone` | `read()` in dB SPL, `dbfs()`, `peak()`, `is_loud(threshold_db=70)`, `frequency(min_db=50)` in Hz, `readinto(buf)`; see below | `nan`, `nan`, `0`, `False`, `nan`, `0` |
| `Radio` | `advertise(name=None, value=None, size=2)`, `listen(on=True)`, `scan(duration_ms)`, `devices(prefix="")`, `value(name)`, `rssi(name)`, `received(name)`; see [Radio](#radio) | the calls do nothing; `0`, `[]`, `None`, `None`, `False` |

`Compass.heading()` is for the board held flat: 0 when the top edge of the screen (the
edge with the USB connector, which is on the back of the board) points north, then
clockwise. `Compass.heading_tilt_compensated()`
also reads the accelerometer and corrects the heading when the board is tilted, up to
about 60 degrees; it equals `heading()` when flat and is `nan` when either sensor is
missing. Its first call with a working compass sets the ISM330DL to +-8 g at 104 Hz, as
`Accelerometer` does; without the compass, it leaves the accelerometer untouched.
A missing accelerometer is reported once, under the `Accelerometer` name. It needs the
3D calibration of `calibrate()` or of the board config: after `calibrate_minmax_2d()` on
the driver, it is meaningless.

`Accelerometer.is_falling(threshold_g=0.3)` is `True` while `strength()` is
below `threshold_g`: in free fall, the accelerometer reads close to 0 g. As
`is_shaken()`, it is computed from `strength()`, not by an interrupt of the
chip: a loop must call it during the fall (a fall of 20 cm lasts 200 ms).
`Accelerometer.orientation()` gives the text of the ISM330DL driver
(`orientation()`): `"SCREEN_UP"`, `"SCREEN_DOWN"`, `"TOP_EDGE_DOWN"`,
`"BOTTOM_EDGE_DOWN"`, `"LEFT_EDGE_DOWN"` or `"RIGHT_EDGE_DOWN"` when one axis
reads more than 0.75 g, `"MOVING"` otherwise.

When a vector is missing, `read()` returns `Vector(nan, nan, nan)`.

`Humidity.dew_point()` is the dew point in °C, from `read()` and the
temperature of `Temperature` (its calibration included), with the Magnus
formula of `bme280.dew_point_from()`, on every release. It is `nan` when
either sensor is missing; a missing temperature sensor is reported under the
`Temperature` name.

`Battery.health()` is the state of health of the gauge, the capacity left
compared with a new battery, in %. `Battery.temperature()` is the temperature
the gauge measures, in °C. `Battery.minutes_left()` is `capacity()` × 60 /
|`current()`| while the battery discharges (negative current), in whole
minutes, and -1 otherwise (idle, charging or no gauge).

Statuses are `Status.OK`, `Status.NOT_STARTED`, `Status.NOT_RESPONDING`,
`Status.NOT_ON_THIS_BOARD`, `Status.UNKNOWN_BOARD` and, for the screen, the
microphone and the radio only, `Status.NO_MEMORY`. `error()` gives `""` when OK, then
`"not started"`, `"no answer"`, `"not on this board"`, `"unknown board"` or
`"no memory"`.

#### Screen

```python
from steami import Screen

screen = Screen()  # touches no hardware
screen.clear()
screen.title("STeaMi")
screen.value(21.5, unit="C")
screen.show()
```

`Screen` draws on the screen of the board, whatever the release. It has the
common form (`begin()`, `is_available()`, `status()`, `error()`, `chip()`) and
the whole drawing API of `steami_screen.Screen`: `title`, `value`, `subtitle`,
`bar`, `gauge`, `graph`, `menu`, `compass`, `watch`, `face`, `text`, `line`,
`circle`, `rect`, `pixel`, `clear`, `show`, and `width`, `height`, `center`,
`radius`, `k`, `u()`. See the `steami_screen` README for the widgets and for
the scaling from 128 to 240 pixels.

`begin()`, or the first drawing call or size read, starts the shared display
(`Steami.display()`); every `Screen` draws on the same one. Without a screen,
the drawing calls do nothing and `show()` returns quietly:

* on an unknown release, the status is `Status.UNKNOWN_BOARD` (E30), and
  `width` and `height` are 128, the default size of `steami_screen`;
* when the frame does not fit in RAM (28 800 bytes in one block on V1c, 8 192
  on V1a/V1b), the status is `Status.NO_MEMORY` (E31), `chip()` still names
  the panel, and `width` and `height` are its size. Call `begin()` on the `Screen` first
  in the program, before the heap is fragmented: creating it allocates
  nothing, `begin()` (or the first drawing call) allocates the frame.

#### Microphone

```python
from steami import Microphone

mic = Microphone()  # touches no hardware
mic.set_window(200)  # level window, 1 to 4000 ms (default 100); does not start it
while True:
    if mic.level_ready():  # the first call starts the microphone
        print(mic.read())  # dB SPL of the last completed window
```

`Microphone` reads the IMP34DT05 PDM microphone (`MIC_CLK` PA3, `MIC_IN`
PA10), on every release, through SAI1 and its DMA. `begin()`, or the first
reading (`read()`, `dbfs()`, `peak()`, `is_loud()`, `level_ready()`,
`frequency()`, `readinto()`), starts the shared driver
(`Steami.imp34dt05()`): every `Microphone` reads the same stream. The
settings (`set_window()`, `set_volume()`, `window()`, `volume()`) never start
it: they are kept and applied at each start, also after `end()` and
`Steami.end()`.

| Method | Gives |
|---|---|
| `read()` | dB SPL of the last completed level window, offset included; `nan` when unavailable or at volume 0 |
| `dbfs()` | dBFS of the same window, not below -120 |
| `peak()` | largest absolute sample of the same window, 0 to 32768 |
| `level_ready()` | `True` when a window completed since the last level reading, by any object or by the driver |
| `set_window(ms)`, `window()` | length of the level window, 1 to 4000 ms, 100 by default |
| `set_offset(db)`, `offset()` | dB added by `read()` of this object |
| `set_volume(v)`, `volume()` | digital gain 2 × v, v from 0 (mute) to 6, 5 by default; `False` when out of range or when the microphone did not answer (E10) |
| `frequency(min_db=50)` | Hz of the strongest component of 512 new samples (blocks about 35 ms); `nan` below `min_db` dB SPL (offset included) and at volume 0 |
| `readinto(buf)` | fills an `array('h')` with new samples (blocks `len(buf)` / 16 ms) and returns how many; `TypeError` for any other buffer |
| `is_loud(threshold_db=70)` | `read() > threshold_db` |

`read()`, `dbfs()`, `peak()` and `is_loud()` clear `level_ready()`;
`level_ready()` itself does not. The first of these reads after `begin()`
waits for the first window (at most `window()` + 20 ms); after it, they never
wait and return the last completed window, the same one twice when the loop is
faster than the window.

A new volume applies from the next window: `set_volume()` drops the window in
progress, so that no window mixes two gains, and the last completed window
keeps the volume it was measured at (`read()` right after `set_volume()`
gives the same value as before it). Setting the same volume again changes
nothing.

The estimate uses the sensitivity of the datasheet (-26 dBFS at 94 dB SPL):
`dB SPL = dBFS - 20 log10(2 v) + 120 + offset`, that is `dBFS + 100` at volume
5. The offset is the one of `set_offset()` plus the stored calibration (`mi`
key, written by `steami_config/examples/calibrate_microphone.py` against a sound
level meter). It reads from about 30 dB SPL (the noise of the microphone) to 100
(the digital clipping) at volume 5; use `set_volume(1)` in very loud places
(clipping near 114 dB SPL). It is not weighted (Z): a low rumble reads louder
than on a sound meter in dB(A). A gauge from 30 to 100 suits it
(`screen.gauge(db, 30, 100)`); use a window of 200 ms for a sound meter
with `show()`, of 10 to 20 ms to catch hand claps.

The microphone takes about 7 300 bytes of RAM (DMA buffers, sample ring and
filter). **Create the Screen before the microphone**: call `begin()` on the
`Screen` first in the program, while the heap is not fragmented. When the
buffers do not fit, the driver collects the heap and tries once more; if they
still do not fit, the status is `Status.NO_MEMORY` (E31), the reads return
`nan`, 0 or `False`, and the next `begin()` tries again. `frequency()` puts its
FFT arrays (about 5 KB) on the C stack and borrows no large block from the heap
(only the small result). Only a call made with too little C stack left (deep in nested calls) borrows
them from the heap: when they do not fit, the driver collects the heap and
measures once more; if they still do not fit, `frequency()` raises
`MemoryError`, the stream keeps running and the next call tries again.

`end()` stops the microphone and frees SAI1, its DMA channel and the buffers;
so does `Steami.end()`, also after a restart that failed (E10). `Steami.end()`
also resets the offset of a stored calibration (`mi`) to 0, as Arduino. After
`Steami.end()` or `power_off()` on the driver, the reads return `nan`, 0 or
`False` until the next `begin()`, which starts the stream again. After `end()`,
the object is back to `Status.NOT_STARTED`: its next reading (or
`level_ready()`) starts the microphone again and takes its RAM back, as for
every class not started; the other `Microphone` objects read `nan` while it is
stopped. To keep the RAM free, stop reading after `end()`.
A microphone that did not answer (E10) is not probed again by the other
objects nor by `Steami.imp34dt05()`: they give `Status.NOT_RESPONDING` and
`None` at once, and `set_volume()` gives `False`, until `end()`,
`Steami.end()` or an explicit `begin()`, which probes it again.
A stream that still runs but no longer delivers
samples (after `machine.freq()` or a `lightsleep()`) is restarted once by the
next read, which then waits for the new first window; when it stays silent,
E10 is reported and the status is `Status.NOT_RESPONDING`.

Same methods as Arduino `SteamiMicrophone` (spec section 9):

| Arduino `SteamiMicrophone` | MicroPython `steami.Microphone` | Difference |
|---|---|---|
| `begin()` / `end()` | `begin()` / `end()` | — |
| `isAvailable()`, `status()`, `error()`, `chip()` | `is_available()`, `status()`, `error()`, `chip()` | Only MicroPython can be in `NO_MEMORY` (E31): the Arduino driver is static |
| `float read()` | `read()` | — |
| `float dbfs()` | `dbfs()` | — |
| `uint16_t peak()` | `peak()` | — |
| `bool levelReady()` | `level_ready()` | — |
| `setWindow(ms)`, `window()` | `set_window(ms)`, `window()` | — |
| `setOffset(db)`, `offset()` | `set_offset(db)`, `offset()` | — |
| `setVolume(v)`, `volume()` | `set_volume(v)`, `volume()` | — |
| `frequency(float minDb = 50)` | `frequency(min_db=50)` | Clock accuracy: HSI ±1 % under Arduino, HSE crystal under MicroPython |
| `readInto(int16_t*, count)` | `readinto(buf)` | Explicit buffer and count in C++; `array('h')` only in Python (`TypeError` otherwise). Both return a sample count |
| `isLoud(float thresholdDb = 70)` | `is_loud(threshold_db=70)` | — |
| `steamiImp34dt05()` → pointer or `nullptr` | `Steami.imp34dt05()` → driver or `None` | Free function in C++, method of `Steami` in Python. Both start the driver |
| `Steami.end()` stops the microphone | `Steami.end()` stops the microphone | — |
| E10 "PDM, MIC_CLK PA3 / MIC_IN PA10 … Check the board or try another one." | the same | Signed `SteamiMicrophone` / `Microphone`, as for every class |

The driver keeps its own names in both languages: `set_level_window_ms`,
`level_db_spl`, `dominant_frequency_hz` and a non-blocking `readinto(buf)`
(see the `im34dt05` README).

#### Routing

Each function uses the chip of this table, the same as Arduino. V1a and V1b are
routed identically.

| Function | V1a / V1b | V1c | Unknown release |
|---|---|---|---|
| Temperature | WSEN-HIDS, then WSEN-PADS | BME280 | BME280, WSEN-HIDS, WSEN-PADS |
| Humidity | WSEN-HIDS | BME280 | BME280, WSEN-HIDS |
| Pressure | WSEN-PADS | BME280 | BME280, WSEN-PADS |
| Light, Color, Gesture | APDS-9960 | none (E20) | APDS-9960 |
| Distance, Proximity | VL53L1X | VL53L1X | VL53L1X |
| Accelerometer, Gyroscope | ISM330DL | ISM330DL | ISM330DL |
| Magnetometer, Compass | LIS2MDL | LIS2MDL | LIS2MDL |
| Battery | BQ27441 | BQ27441 | BQ27441 |
| Buttons | A, B, MENU on the MCU; D-pad on MCP23009E | same | same |
| Pads | MCP23009E | MCP23009E | MCP23009E |
| UsbFile | DAPLink bridge (I2C 0x3B) | same | same |
| Screen | SSD1327 | GC9A01 | none (E30) |
| Microphone | IMP34DT05 | IMP34DT05 | IMP34DT05 |

#### Calibration

The calibrations of the DAPLink config zone (`tc`, `cm`, `ca`, `mi`; see
`steami_config`) are applied automatically, once per chip, on first use, even
when the release is forced. The `mi` offset of the microphone goes to the
shared driver (`set_level_offset()`), so every `Microphone` object and
`Steami.imp34dt05()` read it; `Microphone.set_offset()` adds on top, as
`Temperature.set_offset()` does. The config zone is read before the microphone
stream starts (it takes about half a second, longer than the 64 ms ring), so
a program starts with an empty ring and `overruns()` at 0. For the WSEN-HIDS, the `tc.hid` key is used
like in Arduino, or `tc.hts` when `tc.hid` is missing or is the identity (the
key that older versions of `steami_config/examples/calibrate_temperature.py`
wrote, through the removed HTS221 driver; the current tool removes it). Arduino
reads it the same way (steamicc/arduino-steami-lib#301).

`Magnetometer.calibrate(seconds=12, save=False)` and `Compass.calibrate()`
keep their min/max calibration in the shared driver until the next reset.
With `save=True`, they also write it to the config zone (`cm` key): **this
changes the board**. `Steami.calibrate()` then applies it after a reset, as a
calibration of the `steami_config` tool, and `Steami.calibrated(Chip.LIS2MDL)`
is `True` at once. They return `True` when every axis was turned enough
(`SteamiConfig.unturned_magnetometer_axis()`) and, with `save=True`, once the
calibration is written; `False` otherwise. Nothing
is written when an axis was not turned enough, when the calibration failed
(a read error), without a config zone, or when the zone does not hold valid
JSON. The
zone is read again before it is written, so its other settings (board name,
revision, other calibrations) are kept; a zone the board read with settings
and that now reads empty three times is not written. A write that fails
after the erase of the zone is tried again, twice.

### Fast distances

`Distance.set_fast()` makes the sensor measure about 25 times per second, up to about 1.3 m,
to follow a moving object. Each `read()` or `cm()` then waits for the next measure (about
40 ms), so the loop needs no `sleep()` and never gets the same measure twice:

```python
from time import ticks_diff, ticks_ms

from steami import Distance

distance = Distance()
distance.set_fast()
start = ticks_ms()
while True:
    mm = distance.read()
    print(ticks_diff(ticks_ms(), start), mm)
```

`Proximity` reads the same sensor: it becomes fast too, and a program that reads both in a
loop shares the measures between them. After a pause in the program, the first `read()` can
give a measure made at the beginning of the pause. The setting lasts until the program ends.
For other settings (longer range, 40 measures per second), see `set_continuous()` in the
[VL53L1X driver](../vl53l1x/README.md#measurement-rate), with `Steami.vl53l1x()`.

### Buzzer

```python
from steami import tone, no_tone

tone(440)  # A4 until no_tone() or the next tone()
tone(880, 200)  # stops by itself after 200 ms, without blocking
no_tone()
```

`tone(frequency, duration_ms=0)` and `no_tone()` mirror Arduino `tone()` and
`noTone()`: a 50 % square wave on `SPEAKER` (PA11), Timer 1 channel 4, created
on first call. A frequency of 0 or less silences the buzzer. A decimal
duration (`100 / 2`, for example) is rounded down, as Arduino does. The timed
stop uses a one-shot soft `machine.Timer`.

### LED

```python
from steami import Led

led = Led()  # touches no hardware
led.on(Led.RED)
led.on(Led.GREEN)  # red and green: yellow
led.toggle(Led.RED)  # green only
led.off()  # the three colours off
```

`Led` drives the RGB LED of the board, on every release: the MCU pins
`LED_RED`, `LED_GREEN` and `LED_BLUE`, lit at 1. Each colour is on or off (no
PWM, so no brightness); lit together, they mix (the three give white).

| Method | Does |
|---|---|
| `on(color)` | lights `Led.RED`, `Led.GREEN` or `Led.BLUE` |
| `off(color=None)` | turns one colour off, or the three with `None` |
| `toggle(color)` | turns one colour on when it is off, off when it is on |

The colours are the texts `"RED"`, `"GREEN"` and `"BLUE"`; any other name
raises `ValueError`, as a wrong button name does. `Led` has no chip, so no
`begin()` or `status()`: the first call on a colour sets its pin as an output.
Every `Led` object drives the same three pins.

### Pads on the expander

The crocodile pads P28, P29, P24 and P25 are GPIO 0 to 3 of the MCP23009E, not
pins of the MCU. `Pad` drives one of them through the shared driver of the
expander (`Steami.mcp23009e()`, the one `Buttons` uses), on every release:

```python
from steami import PAD_P24, PAD_P28, Pad

contact = Pad(PAD_P24)  # touches no hardware
contact.set_input()  # with the pull-up: 1 while open, 0 when grounded
led = Pad(PAD_P28)
led.set_output()  # released (1) until write(0)
led.write(0 if contact.read() == 0 else 1)
```

`Pad(pad)` takes `PAD_P24`, `PAD_P25`, `PAD_P28` or `PAD_P29`; any other value
raises `ValueError`. It has the common form (`begin()`, `is_available()`,
`status()`, `error()`, `chip()`).

| Method | Does |
|---|---|
| `set_input(pullup=True)` | makes the pad an input, with the pull-up of the expander or without it |
| `set_output()` | makes the pad an output, released (1) until `write(0)` |
| `read()` | the level of the pad, 0 or 1 (0 when the expander does not answer) |
| `write(value)` | drives the pad to 0 or releases it (1); a pad that is an input becomes an output first, at that level with no pulse (the latch is written before the direction), as Arduino `write()` |

A pad is an input at power-on. The expander outputs are open-drain: they sink
current (25 mA at most per pin) but do not source it, so `write(1)` leaves the
pad floating. Wire a load such as an LED from 3V3 to the pad and write 0 to
turn it on. When the expander does not answer, E10 is reported once, `read()`
gives 0 and the other calls do nothing.

`PAD_P28`, `PAD_P29`, `PAD_P24` and `PAD_P25` are the GPIO numbers, so they
also work with `MCP23009Pin(Steami.mcp23009e(), PAD_P24, ...)` of the
`mcp23009e` driver.

### File of the USB drive

```python
from steami import UsbFile

usb_file = UsbFile()  # touches no hardware
usb_file.set_name("LOG", "CSV")
usb_file.write_line("seconds,temperature_c")
usb_file.write_line("10,21.5")
```

**These calls change the board.** The DAPLink chip (the STM32F103 next to
the USB connector) keeps one user file in its external flash (W25Q64JV, 8 MB)
and shows it on the USB drive of the board. `UsbFile` writes it through the
I2C bridge of that chip (address 0x3B), with the shared drivers
`Steami.daplink_bridge()` and `Steami.daplink_flash()`, on every release. What
it writes stays after a reset or a power cycle.

**Seeing the file on the USB drive.** The DAPLink chip fixes the name and the
size of the file when it builds the drive: when it starts, and after a program
is copied to the drive. What `UsbFile` writes later does not change them. To see
the new name and all the lines, unplug the USB cable **and** the battery, then
plug the board back in. This is not enough:

- unmounting (ejecting) the drive on the computer and mounting it again: the file
  keeps its old name and its old size, so the lines added since can be cut off, and
  a file that was empty stays missing;
- unplugging the USB cable alone while the battery is connected: it keeps the
  DAPLink chip running.

| Method | Does |
|---|---|
| `set_name(name, ext="CSV")` | names the file in 8.3 form: up to 8 then 3 characters, upper-cased |
| `write_line(text)` | appends `text` and a newline, about 6 ms per byte |
| `is_empty()` | `True` when the file holds nothing, for example to write a header only once; `False` when it holds something or when the bridge does not answer |
| `clear()` | erases the content of the file (the whole external flash), waits for the end of the erase (about 0.4 s for a small file, about 20 s for a full flash, 5 min at most), then reads the start of the file back, as Arduino `clear()`. The config zone is kept |

`set_name()`, `write_line()` and `clear()` return `True` once done, `False` when the bridge does not answer (E10,
reported once) or the write failed (flash full, erase not confirmed). There is a single file,
shared with the other logging scripts (`daplink_flash`, the sound logger of
micropython-steami-sample ...): `write_line()` appends after what it holds. To read it back, use
`Steami.daplink_flash().read()`.

Up to DAPLink 2026-11-29.5, writing gets slower as the file grows; from 2026-12-25.6,
its speed no longer depends on the size. `Steami.i2c()` waits at least 600 ms for the
DAPLink chip; a program that calls `I2C("I2CINT")` itself afterwards sets the
timeout back to 50 ms for every driver. With the older releases, writing to a file of more than about
12 KB, or erasing a file of 8 KB, can then block the internal bus. Use
`Steami.i2c()` instead.

### Radio

```python
from time import sleep_ms

from steami import Radio

radio = Radio()  # touches no hardware
radio.listen()  # keep the last frame of each board heard
while True:
    radio.advertise("STeaMi-S", 287)  # name and an int16, until changed
    if radio.received("STeaMi-R"):  # a new frame since the last call
        print(radio.value("STeaMi-R"), radio.rssi("STeaMi-R"), "dBm")
    print(radio.devices("STeaMi"))  # strongest signal first
    sleep_ms(200)
```

`Radio` sends a name and a value from board to board over BLE, without a
connection and without `asyncio`, like the radio of the micro:bit. It uses
the `bluetooth` module of MicroPython (`gap_advertise()`, `gap_scan()`,
`irq()`) on the STM32WB55 of every release, and needs the BLE HCI Layer
wireless stack ([how to install it](https://wiki.steami.cc/docs/software/preparer/pile-radio)).
It has the common form (`begin()`, `is_available()`, `status()`, `error()`,
`chip()`, which gives `"STM32WB55"`); the first call that needs the radio
activates it.

| Method | Does |
|---|---|
| `advertise(name=None, value=None, size=2)` | advertises `name` (default `name()`) and `value` until changed or `stop_advertising()`, in a non-connectable advertisement; the same frame again changes nothing |
| `set_interval(ms=30)` | time between two advertisements, 20 ms at least (`ValueError` below) |
| `stop_advertising()` | stops advertising; listening goes on |
| `listen(on=True)` | listens in the background; `listen(False)` stops at the end of the running scan (427 ms at most) |
| `scan(duration_ms)` | blocking: empties the table, listens for `duration_ms`, then resumes advertising and listening; returns the number of devices heard |
| `devices(prefix="")` | the names heard within the maximum age, strongest signal first, that start with `prefix`; a device without a name is listed by its address (`"c0:01:02:03:04:05"`) |
| `value(name)` | the value of the last frame of `name`: an `int`, a text, or `None` (no value, a format it does not know, or silent for longer than the maximum age) |
| `rssi(name)` | the signal strength of the last frame of `name`, in dBm, or `None` when silent for longer than the maximum age |
| `received(name)` | `True` when a frame of `name` came since the previous call, as `Buttons.was_pressed()` |
| `set_max_age(ms=3000)` | age after which a silent device is left out of `devices()`, `value()` and `rssi()`; a message counts as a sign of life, and the time this board spends sending one does not count |
| `name()` | the default name, `STeaMi-` and the last two bytes of the address in hexadecimal (`STeaMi-37DE`), as the BLE activities; `""` without radio |
| `end()` | stops advertising and listening and gives `ble.irq` back; the radio stays active |

`value(name)`, `rssi(name)` and `received(name)` also take an address as
`devices()` lists it. With two boards of the same name, they read the one
heard last. The board never hears itself. The table keeps 16 devices: a
new one replaces the one heard first, a device without a name before a named
one. Reading never starts the radio: call `listen()` or `scan()` first.

#### Frame

The frame is the one of the BLE scenarios of micropython-steami-sample and of
their Arduino sketches, byte for byte for integers: the complete name (AD type
0x09), then the manufacturer data (AD type 0xFF) without a company ID and
without Flags. A board running `Radio` and a scenario or Arduino sketch hear
each other.

| Value | Manufacturer data | Example |
|---|---|---|
| `None` | no manufacturer data field | `0A 09 "Beacon_M1"` |
| int, `size=2` (default) | 2 bytes, int16 little-endian, -32768 to 32767 | `287`: `03 FF 1F 01` |
| int, `size=1` | 1 byte, int8, -128 to 127 | `1`: `02 FF 01` |
| text | `02` (STX), then the text in UTF-8, padded with `00` to 3 bytes | `"hi"`: `04 FF 02 68 69` |

A float is rounded to an int. A value that does not fit raises `ValueError`.
A received manufacturer data of 1 byte reads as an int8, of 2 bytes as an
int16, of 3 bytes or more starting with `02` as a text (trailing `00` bytes
removed); anything else reads as `None` (the 0xFFFF company ID of
ble-beacon, the data of a phone).

The whole frame holds 31 bytes: 2 + the name, plus 2 + the data. A text
therefore holds 26 bytes of UTF-8 minus the length of the name: 15 bytes with
the default name `STeaMi-XXXX` (11 characters), 18 with `STeaMi-S`. An accented
letter takes 2 bytes. A longer frame raises `ValueError`.

#### Advertising and listening together

The BLE HCI Layer stack of the STM32WB55 cannot advertise and scan at once
(`gap_scan()` during an advertisement raises `OSError` -642,
`gap_advertise()` during a scan raises -524). When the program both
advertises and listens, `Radio` alternates in the background: it advertises
for a random 100 to 355 ms (one interval at least, when `set_interval()` is
longer), stops, scans for another random 100 to 355 ms, and advertises again
when the stack reports the end of the scan (`_IRQ_SCAN_DONE`). A cycle lasts
0.2 to 0.7 s: a new value takes a few cycles at most to reach another board,
and a board hears about half of the advertisements of the others. Both turns
are drawn at random: with turns of nearly the same length, two boards stay in
step and miss each other for several seconds.
Advertising alone is continuous; listening alone chains scans of 300 to
427 ms. A new value given during a scan goes out at the next advertising
phase; during an advertising phase, at once.

The switches run in the `ble.irq` handler and in one-shot soft
`machine.Timer` callbacks, which MicroPython schedules: never in a hard
interrupt. Only `scan()` blocks.

`Radio` takes `ble.irq`: a program uses `Radio` or `aioble`, not both, and
one `Radio` object. Activating the radio takes RAM from the heap: create the
`Screen` first, then the `Radio`. Without the wireless stack, E10 is reported
once; without RAM, E31; the calls then do nothing.

#### Messages and groups

`Radio` also sends texts and named values, up to 128 bytes of UTF-8, as the
radio of the micro:bit does, with groups.

```python
from steami import Radio

radio = Radio()
radio.set_group(1)  # 0 to 255, 0 by default; the radio starts listening
radio.send("hello")  # a text
radio.send_value("temp", 21.5)  # an int, a float or a text, with a name
message = radio.receive()  # (kind, name, value, sender) or None
```

| Method | Does |
|---|---|
| `set_group(group)` | group of the messages sent and received, 0 to 255 (`ValueError` outside); only the messages of the same group are kept; starts listening |
| `send(text)` | sends a text of 128 bytes at most, and blocks until it is out (up to 3 s more when the air is busy); starts listening; `False` without radio, while sniffing, or when the radio refused a part of the message |
| `send_value(name, value)` | as `send()`, sends a name and an int, a float or a text; the name, a NUL byte and the value as text take 128 bytes at most; a `bool` goes as the int 0 or 1; `ValueError` for a name that is not a text, another type of value, `nan` or an infinity |
| `receive()` | the oldest message heard as `(kind, name, value, sender)`, or `None`; `kind` is 0 for a text (`name` is `None`), 1 for an int, 2 for a float, 3 for a text with a name; `sender` is `"XXXX"`, the end of the sender's `name()`; the first call starts listening |
| `sniff(on=True)` | raw listening of kit message frames from every group (marker `0x03`), without emitting (`advertise()`, `send()` and `send_value()` do nothing); `sniff(False)` returns to normal mode |
| `receive_frame()` | the oldest raw kit frame heard in sniff mode as `(data, rssi)` (`bytes`, `int`), or `None`; queue of 16, no deduplication |
| `sending()` | `True` while `send()` or `send_value()` runs |
| `show_activity(screen, on=True)` | draws a radio icon in a band at the top of `screen` while a message goes out or comes in (off by default); the icon of a message that came in is drawn, then cleared 0.5 s later, by `receive()` or another reading call, never in the middle of your own drawing |

**Listening is automatic.** `set_group()`, `send()`, `send_value()` and
`receive()` start listening when the radio is not listening, so a program
needs no `listen()` to receive or to wait for a quiet air. The exception is a
program that called `listen(False)`: listening then stays off until
`listen()` is called again (`end()` forgets it). A board that only sends
messages therefore also listens between two messages.
The first message after listening started by itself waits 300 ms to listen; a program that called `listen()` itself gets no extra wait.

**Values.** A float travels as text in `%g` (6 significant digits): `3.14159265`
arrives as `3.14159`. A boolean travels as the int 0 or 1 (`True` arrives as
`1`). `nan` and the infinities are refused when sending and dropped when
received.

A message too long raises `ValueError` before anything is sent. The queue
keeps 8 messages in arrival order: beyond, the oldest is lost. A message heard
twice (same sender and number) is kept once for 10 s. `value()` ignores the
frames of messages, and `receive()` ignores the frames of `advertise()`: a
program can use both.

**Durations.** A message goes out in frames of 22 bytes of body at most,
each held 200 ms and sent in 3 rounds: about 0.6 s per frame, plus the
rest of the work: 0.76 s for a short message and 3.8 s for 128 bytes (6 frames),
measured with the icon of `show_activity()`. Below 200 ms per
frame nothing gets through (measured). **A board hears nothing while it
sends**: listening stops during `send()` and resumes after. Two boards that
send at the same time do not hear each other, so `send()` first listens
before talking (listening starts by itself): it waits until no other board (any group) has sent a message
frame for 300 ms, for 3 s at most, then sends anyway. A board can therefore
answer a message at once: the answer waits for the sender to finish. Frames
of `advertise()` never delay a send.

**Frame.** A message is one manufacturer data field (AD type 0xFF), with no
name, of 7 to 28 bytes:

| Byte | Field |
|---|---|
| 0 | marker `0x03` (a frame of `advertise()` never starts with it) |
| 1 | group |
| 2-3 | sender, the last two bytes of the address, little-endian |
| 4 | message number, 8 bits, random at start |
| 5 | `index << 4 | total`, total 1 to 15, index 0 to total-1 |
| 6 | type: 0 text, 1 int, 2 float, 3 text with a name |
| 7-28 | part of the body, 22 bytes at most |

The body is the text for type 0. For types 1 to 3 it is the name, a `0x00`
byte, then the value as text. The body is cut into bytes before the UTF-8
decoding: an accented letter can fall across two frames.

Presses of A, B and MENU made while `send()` blocks are kept once the buttons
have been read a first time: the next `was_pressed()` reports them (several
presses give one). On the D-pad, only one tap between two reads is kept: a
second one is lost, even in another direction.

The example `radio_messages.py` sends `("ping", n)` on A, prints what it
receives and shows the last message on the screen;
`tests/manual/radio_messages_board.py` measures the round trips of 60-byte
messages on three boards.

## Messages

Problems are reported with the same short coded lines as Arduino, each
(who, code) pair once, through `print` by default:

```
[STeaMi] Board V1c (read from the board config, revision 131)
[STeaMi] Light: this STeaMi is a V1c, it has no light sensor (APDS-9960 is on V1a/V1b only). read() will return 0. (E20)
```

| Code | Meaning |
|---|---|
| E01 | Unknown board: no sensor answered, so the release is unknown |
| E02 | Unknown board revision code in the board config |
| E10 | A chip did not answer (the microphone: it sent no sound; the radio: it did not start) |
| E11 | The release (forced or from the config) is contradicted by a chip that does not answer |
| E20 | The function is not on this release |
| E21 | The driver of a V1a/V1b sensor (`wsen_hids`, `wsen_pads`, `apds9960`) is not on the board |
| E30 | Unknown board: the screen cannot be chosen |
| E31 | Not enough RAM for the screen frame, the microphone buffers or the radio |

Board-level messages are signed `SteamiBoard`; function messages are signed
with the Python class name (`Light`, `Temperature`...).

There is no E03 (no `#define`).
`Steami.set_logger(fn)` redirects the lines, `Steami.set_logger(None)`
silences them, and `Steami.last_error()` returns the last one.

## Differences from Arduino

* Messages name the Python class (`Temperature`, not `SteamiTemperature`), and
  the advice for a forced release is `Steami.begin("V1c")`.
* `Steami.begin("V1c")` replaces the `#define STEAMI_BOARD_V1C` of Arduino: so
  there is no E03.
* E21 has no Arduino equivalent: a sketch holds the drivers it uses.
* Three-axis reads return a `Vector` namedtuple with fields `x`, `y`, `z`,
  instead of `SteamiVector`.
* `Color.read()` returns a tuple, because Python has no output arguments.
  Arduino's boolean result is replaced by `is_available()`. `Color.rgb()`
  returns a tuple `(r, g, b)` (a `steami_screen` colour) instead of
  `SteamiRgb`, and `(0, 0, 0)` where Arduino returns `STEAMI_BLACK`.
* `Steami.revision()` returns `None` when no revision was read (no config
  zone, no `rev` in it, release forced before any detection), where Arduino
  returns -1. Like Arduino, it returns the code read even when it is not a
  valid revision (42, or a code of another generation):
  `Steami.schematic_index()` returns `None` then (Arduino 0xFF), and
  `is_prototype()` is `False`.
* `Gesture.read()` returns a text (`Gesture.RIGHT == "RIGHT"`), where Arduino
  returns a `SteamiGesture::Direction` value.
* Buttons are named by strings: `"A"`, `"B"`, `"MENU"`, `"UP"`, `"DOWN"`,
  `"LEFT"`, `"RIGHT"`. Any other name raises `ValueError`, where Arduino
  returns false for `SteamiButton::NONE`.
* `Buttons.wait_for_press(None)` waits forever. `wait_for_press(0)` does not
  wait (beyond the 20 ms second read of a D-pad change, see below): it
  samples, drops the presses found, samples again and returns `None` unless
  a press came between the two samples. Arduino uses 0 for "forever".
* Debounce is the Arduino 20 ms lock-out: a change is taken at once, then the
  bounces of the next 20 ms are ignored. As in Arduino, a tap made between
  two calls is not missed. A, B and MENU get a hard IRQ on both edges
  (`Pin.irq(hard=True)`, EXTI lines 7, 8 and 0): a tap between two calls
  gives `was_pressed()` and `was_released()` at the next call. The D-pad has
  no MCU interrupt (`INT_EXPANDER`, PB0, shares EXTI line 0 with MENU, PA0):
  each call reads the latch of the MCP23009E (`interrupt_event()`), which
  keeps the first change since the previous read, and takes it at once. A
  call that sees a D-pad change reads the expander again 20 ms later, and
  only the level then counts (a bounce, or the lever touching the opposite
  direction on its way back, is not a press): that call takes 20 ms more,
  40 ms at most. A tap between two calls then gives `was_pressed()` and
  `was_released()` at the next call, as on A (issue arduino-steami-lib#341).
  `was_pressed()` and `was_released()` are flags: several taps between two
  calls give one. `get_presses(b)` counts every press since its last call
  for that button, up to 255, like `get_presses()` on the micro:bit
  (Arduino `getPresses()`): a program that counts taps with a slow loop uses
  it. A button held at the first call is not a press, and a tap made between
  `begin()` and the first call is not counted. Two D-pad taps between two reads of the expander still give one: the
  chip latches the first change only. With several `Buttons` objects, those
  taps go to the one started or called last; every object follows the
  levels of all the buttons.
* `Buttons` cannot share EXTI line 0 with
  `MCP23009E(interrupt_pin=Pin("INT_EXPANDER"))`, as in the mcp23009e
  example `sleep_on_button.py`: when the line is
  already taken, MENU is only sampled at each call; when `Buttons` took it
  first, the later `Pin.irq()` raises `OSError`. Pad callbacks set with
  `Steami.mcp23009e().interrupt_on_*()` are still called, by every
  `Buttons` call. As in Arduino, such a callback cannot stop `Buttons`: an
  exception it raises is printed (`sys.print_exception()`, as for an IRQ
  handler) and the call returns its result. `interrupt_event()` called by
  the program itself still raises it. `Buttons` follows the D-pad with
  `MCP23009E.watch_changes()`, a callback the program does not replace: a
  callback the program registers on a D-pad bit runs too, and
  `disable_interrupt()` on a D-pad bit stops only the program's callbacks.
  Such a callback gets every raw edge of the expander, without the debounce
  of `Buttons`: it can see more presses than `get_presses()` when a contact
  bounces. Use `Buttons` to count presses.
  After a `reset()` of the expander, or after `power_on()` following a
  `power_off()`, the next call sets the D-pad up again, calls made while the
  expander was off included (the D-pad then reads released). A direction
  that a bus error left unregistered is set up again by the next calls too,
  its level read then (held: a press); the directions registered before or
  after it stay followed, and only the failed ones are set up again. Setting
  the D-pad up reads the latch before the level, the first time included: a
  tap made while a call sets it up again is counted. When a bus error stops
  that call from reading the level of the D-pad, the next call reads it
  again: a held direction is not taken as released meanwhile. Arduino:
  `watchChanges()`, `watchDpad()`.
* `Steami.end()` also resets the logger to `print`; Arduino keeps it.
* `tone(frequency, duration_ms)` takes no pin: the board has one buzzer.
  Arduino calls `tone(SPEAKER, frequency, duration)`.
* The pad constants are `PAD_P24`... where Arduino has `STEAMI_PAD_P24`...
* `Led` colours are texts (`Led.RED == "RED"`), as the `Gesture` directions.
* `Steami.begin()` returns the release text (truthy when the release is
  known) where Arduino returns a bool.
* Statuses are class constants (`Status.OK`, ...).
* `Steami.config()` loads the config zone on demand, on its first call.
  Arduino's `config()` returns `nullptr` until detection or `calibrate()` has
  loaded it.
* `Steami.print_info()` sends its lines through the logger only (see
  `set_logger()`); there is no `printInfo(Print& out)` with an output
  argument.
* `Screen` is `SteamiScreen`, with the `steami_screen` widgets. Its frame is
  16 colours (28 800 bytes on V1c) instead of RGB565 (115 200 bytes), so E31
  gives that size.
* On an unknown release, `width` and `height` are 128 (the default size of
  `steami_screen`), where Arduino gives 0: the widgets need a size to lay
  out. When the frame does not fit in RAM, both give the panel's size.
* A screen that did not fit in RAM is tried again by the next `begin()` of a
  new `Screen` or by `Steami.display()`; Arduino keeps the failure until
  `Steami.end()`.
* `Radio` has no Arduino class yet (`SteamiRadio`): the Arduino sketches of
  the BLE scenarios build the same frame with STM32duinoBLE.

## Testing

```bash
python -m pytest tests/ -k mock
```
