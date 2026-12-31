# VL53L1X MicroPython Driver

MicroPython driver for the **VL53L1X Time-of-Flight (ToF) distance sensor**.

This library is a port of [vl53l1x_pico](https://github.com/drakxtwo/vl53l1x_pico).

## Features

* Time-of-Flight distance measurement in millimeters
* Model ID verification on initialization
* Start / stop ranging control
* Data-ready polling
* Power management (on/off, reset)
* Continuous measurement support
* Short or long distance mode, timing budget and measurement period

## Hardware

| Feature              | Value                |
| -------------------- | -------------------- |
| Technology           | Time-of-Flight (ToF) |
| Range                | Up to ~4 meters      |
| Accuracy             | ± 3% (typical)       |
| Field of View        | 27°                  |
| Interface            | I²C                  |
| Default I²C address  | `0x29`               |
| Device ID            | `0xEACC`             |

STeaMi releases: V1a, V1b and V1c.

## Quick start

```python
from machine import I2C
from vl53l1x import VL53L1X

i2c = I2C("I2CINT")
tof = VL53L1X(i2c)

distance = tof.read()
print("Distance:", distance, "mm")
```

## Examples

| File                   | Description                                                  |
| ---------------------- | ------------------------------------------------------------ |
| `distance.py`          | Continuous distance measurement loop                         |
| `object_counter.py`    | Count the objects passing in front of the sensor             |
| `gesture_detection.py` | Toggle the blue LED with a quick hand wave                   |

```bash
mpremote soft-reset mount lib/vl53l1x run lib/vl53l1x/examples/distance.py
```

## API

### Initialization

```python
tof = VL53L1X(i2c, address=0x29)
```

The constructor checks the device ID (`0xEACC`) and raises `OSError` if the sensor is not detected.

### Measurement

* `distance_mm()` — read distance in millimeters (triggers ranging if needed); `0` when the
  measure is not valid (no target, weak signal…)
* `read()` — alias for `distance_mm()`
* `range_status()` — status of the last `distance_mm()`, numbered as in ST's driver:
  `0` valid, `1` sigma failed, `2` signal failed (no target or weak signal), `7` wrap-around,
  `255` unknown (no measure yet, or a timeout)

### Ranging Control

* `start_ranging()` — start continuous ranging
* `stop_ranging()` — stop ranging
* `data_ready()` — check if new data is available
* `set_continuous(budget_ms=100, period_ms=None, mode="long")` — choose the settings below and
  start continuous ranging

### Measurement rate

Without `set_continuous()`, the driver keeps its default settings, and every read that has to
wait starts the measurement again: about 5 distances per second.

After `set_continuous()`, the sensor measures every `period_ms` on its own, and each
`distance_mm()` waits for the next measurement, then returns it:

```python
tof.set_continuous(33, mode="short")  # one distance every 38 ms, about 26 per second
while True:
    print(tof.distance_mm())
```

| Parameter | Values |
| --- | --- |
| `budget_ms` | duration of one measurement: `20`, `33`, `50`, `100`, `200` or `500`, and `15` in short mode only. A longer one is steadier and sees farther. |
| `period_ms` | time between two measurements, from `budget_ms` to `1000`; `None` for `budget_ms + 5` |
| `mode` | `"short"`: up to about 1.3 m, less sensitive to ambient light; `"long"`: up to 4 m in the dark with a budget of 200 ms (figures of ST's driver) |

Any other value raises `ValueError`, before anything is sent to the sensor. The settings last
until `reset()` or `power_off()`: create a new `VL53L1X` object after either one, before calling
`set_continuous()` again, because only the constructor loads the sensor configuration. To do something else while waiting, test `data_ready()` before
`distance_mm()`. The sensor keeps a measurement until it is read: after a pause in the program,
the first distance can be an old one.

### Device Control

* `device_id()` — read sensor model ID (returns `0xEACC`)
* `reset()` — hardware reset via SOFT_RESET register (takes ~100 ms)

### Power Management

* `power_on()` — power up sensor
* `power_off()` — power down sensor

## Notes

* The sensor requires initialization time after power-on (~200 ms).
* The driver automatically waits for data readiness before returning a measurement.
* Distance measurements are returned in millimeters.
* Only the raw status 9 of `RESULT__RANGE_STATUS` (`0x0089`, bits 4:0) is a valid measure; the
  other codes are mapped like `VL53L1X_GetRangeStatus()` in ST's ULD driver.
* The register values of `set_continuous()` come from ST's
  [VL53L1X ULD driver](https://www.st.com/en/embedded-software/stsw-img009.html)
  (Copyright (c) 2017, STMicroelectronics), used under its BSD 3-clause license, whose text is
  in [`device.py`](vl53l1x/device.py).
