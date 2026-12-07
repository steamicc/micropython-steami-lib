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
mpremote mount lib/vl53l1x run lib/vl53l1x/examples/distance.py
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
