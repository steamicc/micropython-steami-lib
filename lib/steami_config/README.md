# STeaMi Config

Persistent configuration module for the STeaMi board.

Configuration data (board info, sensor calibration) is stored as compact JSON
in the STM32F103 internal flash config zone (1 KB) and survives MicroPython
firmware updates and `clear_flash` operations.

## Dependencies

* `daplink_bridge` — low-level I2C bridge and config zone access

## Quick start

```python
from machine import I2C
from daplink_bridge import DaplinkBridge
from steami_config import SteamiConfig

i2c = I2C("I2CINT", timeout=600_000)  # see "Bus timeout" in daplink_flash
config = SteamiConfig(DaplinkBridge(i2c))
config.load()

print(config.board_name)
print(config.board_revision)
```

## Examples

| Example | Description |
| ------- | ----------- |
| `show_config.py` | Display current board configuration |
| `calibrate_temperature.py` | Calibrate the temperature sensors against the BME280 (V1c) or the WSEN-HIDS (V1a/V1b), with `steami` |
| `calibrate_accelerometer.py` | Calibrate ISM330DL accelerometer bias and persist it; refuses a tilted or upside-down board |
| `calibrate_microphone.py` | Calibrate the dB SPL level of the IMP34DT05 against a reference sound level meter (`REFERENCE_DB_SPL` to edit) and persist the offset, with `steami` |
| `boot_counter.py` | Increment and display the boot counter |
| `erase_config.py` | Erase the whole config zone after a press on A (B, or no press for 10 s, cancels); the way out of a zone that does not hold valid JSON |
| `populate_demo_config.py` | **WARNING:** Overwrites all config with demo values (testing only), after a press on A (B, or no press for 10 s, cancels); writes revision 131, so a V1a or a V1b is then taken for a V1c |

The `calibrate_*` examples save nothing from a bad measurement:
`calibrate_accelerometer.py` stops when the board is not flat, screen up
(the average must stay within 0.15 g of `(0, 0, -1 g)`; screen down would
give `oz` close to 2 g), and `calibrate_microphone.py` stops when no level
was measured in 5 s. The compass calibration is in
`lib/steami/examples/compass_calibration.py`, which keeps nothing when the
board was not turned enough. When `save()` fails, they print the reason; when
the zone may have been erased, they save again, then say that the zone may be
empty and must be saved again.

They also keep the other stored settings: an empty read of the zone is tried
again (up to 3 reads), and a zone that does not hold valid JSON is refused
("nothing changed"), since `save()` would write over it. `erase_config.py` is
the way out of such a zone: it erases it, after a press on A, and the next
`calibrate_*` run writes a new one.

Same checks and messages as the Arduino examples of the same name.

Run with mpremote:

```sh
mpremote soft-reset mount lib exec "
import sys
sys.path.insert(0, '/remote/steami_config')
sys.path.insert(0, '/remote/daplink_bridge')
exec(open('/remote/steami_config/examples/show_config.py').read())
"
```

## API

### Persistence

```python
config.load()  # read config zone -> JSON -> internal dict
config.save()  # internal dict -> JSON -> config zone
```

`load()` gives an empty config for an empty zone, but also for a zone that
does not hold valid JSON (and for a failed first read): `save()` would then
write over the other settings. `load_strict()` raises `ValueError` instead,
and leaves the settings in memory unchanged, for a zone that does not hold a
JSON object (`bool load()` of the Arduino `SteamiConfig`); `is_empty()` is
`True` when no value is set (`isEmpty()` in Arduino). The `calibrate_*`
examples use them to read an empty zone again before trusting it, and to
refuse an invalid one.

#### When save() fails

The config zone is flash: `save()` has to erase it before writing the new
JSON, so a write that fails after the erase leaves the zone empty or
partial. Every check that can fail without touching the zone (values, size,
config zone) runs before the erase. On failure `save()` raises
`SteamiConfigSaveError`, an `OSError`:

| `reason` | Message | `zone_may_be_empty` |
| -------- | ------- | ------------------- |
| `NO_CONFIG_ZONE` | no DAPLink config zone, nothing written | `False` |
| `TOO_LARGE` | the settings do not fit in the config zone, nothing written | `False` |
| `INVALID_VALUE` | a calibration is not a valid number, nothing written (NaN, infinite, or 2^31 and more) | `False` |
| `ERASE_FAILED` | the erase of the config zone failed, the zone may be partly erased | `True` |
| `WRITE_FAILED` | the write failed after the erase, the config zone is empty or partial | `True` |

When `zone_may_be_empty` is `True`, the settings are still in memory: call
`save()` again before the board is reset.

```python
from steami_config import SteamiConfigSaveError

try:
    config.save()
except SteamiConfigSaveError as err:
    print("Save failed:", err)
    if err.zone_may_be_empty:
        config.save()  # the settings are still in memory
```

Same reasons and messages as `lastSaveError()` and `saveErrorText()` in the
Arduino `SteamiConfig`.

### Board Info

```python
config.board_revision  # -> int or None
config.board_revision = 131  # series V1c (schematic index C1)

config.board_name  # -> str or None
config.board_name = "STeaMi-01"
```

#### Board revision code

`board_revision` is a three-digit decimal code, written at the factory:

| Digit    | Meaning         | Values                                                  |
| -------- | --------------- | ------------------------------------------------------- |
| hundreds | generation      | 1 = V1                                                  |
| tens     | release         | 1 = a, 2 = b, 3 = c                                     |
| units    | schematic index | 0 = prototype (A, B, C), 1 = series (A1, B1, C1)        |

So A = 110, A1 = 111, B = 120, B1 = 121, C = 130, C1 = 131. Any other value
(for example the `3` written by older examples) is not a valid code. Boards
already in classrooms have no code yet: detect the release from the sensors
instead (BME280 on V1c; WSEN-HIDS, WSEN-PADS and APDS-9960 on V1a/V1b). The
same code is used by the Arduino library and documented on the STeaMi wiki.

### Temperature Calibration

Five sensors are supported: `wsen_hids`, `wsen_pads`, `bme280`, `lis2mdl`,
`ism330dl`. The name `hts221` is still accepted: it reads and writes the `hts`
key that older calibration tools filled for the chip at 0x5F, which is the
WSEN-HIDS (no STeaMi board has an HTS221). `steami` falls back on it for the
WSEN-HIDS.

#### Store calibration

```python
config.set_temperature_calibration("wsen_hids", gain=1.0, offset=-0.5)
```

#### Read calibration

```python
cal = config.get_temperature_calibration("wsen_hids")
# -> {"gain": 1.0, "offset": -0.5}   or   None
```

#### Clear calibration

```python
config.clear_temperature_calibration("hts221")
# the "hts" entry is gone; the other sensors keep theirs
```

Same as Arduino `clearTemperatureCalibration()`. An unknown sensor name raises
`ValueError`.

#### Apply calibration to a sensor

```python
from wsen_hids import WSEN_HIDS

hids = WSEN_HIDS(i2c)
config.apply_temperature_calibration(hids)
# hids._temp_gain and hids._temp_offset are now set
```

The sensor class name is used for lookup (`WSEN_HIDS` -> `"wsen_hids"`).

### Magnetometer Calibration

Store and restore hard-iron and soft-iron calibration for the LIS2MDL.

#### Store calibration

```python
config.set_magnetometer_calibration(
    hard_iron_x=12.3,
    hard_iron_y=-5.1,
    hard_iron_z=0.8,
    soft_iron_x=1.01,
    soft_iron_y=0.98,
    soft_iron_z=1.0,
)
```

#### Read calibration

```python
cal = config.get_magnetometer_calibration()
# -> {"hard_iron_x": 12.3, ..., "soft_iron_z": 1.0}   or   None
```

#### Apply calibration to a sensor

```python
from lis2mdl import LIS2MDL

mag = LIS2MDL(i2c)
config.apply_magnetometer_calibration(mag)
# mag.x_off, y_off, z_off, x_scale, y_scale, z_scale are now set
```

#### Check a calibration before saving it

A min/max calibration of a board that was not turned is valid but useless:
the offsets are the field itself and the scales are the noise range (a few
LSB instead of about 300 LSB for the Earth field), so the heading is random.
`SteamiConfig.unturned_magnetometer_axis(sx, sy, sz)` returns the first axis
(`"X"`, `"Y"`, `"Z"`) whose range (2 x soft-iron scale, in LSB) is under
`SteamiConfig.MIN_MAGNETOMETER_RANGE_LSB` (200 LSB, about 30 uT), or NaN (refused too),
and `None` when the three are plausible:

```python
mag.calibrate_minmax_3d()
if SteamiConfig.unturned_magnetometer_axis(mag.x_scale, mag.y_scale, mag.z_scale):
    pass  # the board was not turned enough on that axis: save nothing
```

### Accelerometer Calibration

Store and restore accelerometer bias offsets for the ISM330DL.

#### Store calibration

```python
config.set_accelerometer_calibration(ox=0.01, oy=-0.02, oz=0.03)
```

#### Read calibration

```python
cal = config.get_accelerometer_calibration()
# -> {"ox": 0.01, "oy": -0.02, "oz": 0.03}   or   None
```

#### Apply calibration to a sensor
```python
from ism330dl import ISM330DL

imu = ISM330DL(i2c)
config.apply_accelerometer_calibration(imu)
```

### Microphone Calibration

Store and restore the dB SPL offset of the IMP34DT05 microphone, measured
against a reference sound level meter (`calibrate_microphone.py`).
`Steami.calibrate(Chip.IMP34DT05)` applies it to the shared driver, on first
use of the microphone; `Microphone.set_offset()` adds on top. Same key and
format as the Arduino `SteamiConfig`.

#### Store calibration

```python
config.set_microphone_calibration(offset=-1.5)
```

#### Read calibration

```python
cal = config.get_microphone_calibration()
# -> {"offset": -1.5}   or   None (no "mi" entry, or one without a numeric "o")
```

#### Clear calibration

```python
config.clear_microphone_calibration()
```

#### Apply calibration to a driver

```python
from im34dt05 import IMP34DT05

mic = IMP34DT05()
config.apply_microphone_calibration(mic)  # True when applied
# mic.level_offset() is now -1.5
```

### Boot Counter

Track how many times the board has booted.

#### Set boot counter
```python
config.set_boot_count(0)
```

#### Get boot counter
```python
count = config.get_boot_count()
print("Boot count:", count)
# -> Boot count: 0
```

#### Increment boot counter
```python
config.increment_boot_count()
# -> boot_count = boot_count + 1
```

## JSON Format

Data is stored as compact JSON to fit within 1 KB:

```json
{"rev":131,"name":"STeaMi-01","tc":{"hid":{"g":1.0,"o":-0.5}},"cm":{"hx":12.3,"hy":-5.1,"hz":0.8,"sx":1.01,"sy":0.98,"sz":1.0},"ca":{"ox":0.01,"oy":-0.02,"oz":0.03},"mi":{"o":-1.5},"bc":0}
```

| Key | Content |
| --- | ------- |
| `rev` | Board revision code (int, see [Board revision code](#board-revision-code)) |
| `name` | Board name (str) |
| `tc` | Temperature calibration dict |
| `tc.<key>.g` | Gain factor |
| `tc.<key>.o` | Offset in °C |
| `cm` | Magnetometer calibration dict |
| `cm.hx/hy/hz` | Hard-iron offsets (X, Y, Z) |
| `cm.sx/sy/sz` | Soft-iron scale factors (X, Y, Z) |
| `ca` | Accelerometer calibration dict |
| `ca.ox/oy/oz` | Bias offsets in g (X, Y, Z) |
| `mi` | Microphone calibration dict |
| `mi.o` | dB SPL offset of the IMP34DT05 |
| `bc` | Boot counter |

Sensor short keys: `hid` (WSEN-HIDS), `pad` (WSEN-PADS), `bme` (BME280),
`mag` (LIS2MDL), `ism` (ISM330DL), and `hts`, the legacy key of older
calibration tools for the WSEN-HIDS (read through the name `hts221`).

## Memory Note

Loading all five sensor drivers simultaneously exceeds the STM32WB55 RAM.
Use `gc.collect()` between sensor imports when the drivers are not frozen.
See issue #175 for investigation.
