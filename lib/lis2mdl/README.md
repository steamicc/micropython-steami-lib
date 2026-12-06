# LIS2MDL MicroPython Driver

A complete and feature-rich driver for the **LIS2MDL 3-axis magnetometer** by STMicroelectronics.
This library allows easy integration of the LIS2MDL sensor with MicroPython or CircuitPython boards using I²C.
It provides low-level register access, automatic calibration, heading computation, and tilt compensation — ideal for **digital compasses**, **robot navigation**, and **orientation tracking**.

## Features

* Full **I²C driver** for LIS2MDL
* Supports **10 / 20 / 50 / 100 Hz** output data rates
* **Temperature-compensated** and **low-power** modes
* Read **raw**, **scaled**, or **calibrated** magnetic field data
* **2D and 3D calibration** routines (auto min/max method)
* **Heading computation** (flat or tilt-compensated)
* **Compass direction labels** (N, NE, E, …)
* Built-in **digital low-pass filter** and **offset cancellation** control
* Diagnostic utilities:

  * Register dump
  * Calibration quality metrics
  * Self-test and temperature readout

## Hardware

* **LIS2MDL** 3-axis magnetometer (STMicroelectronics)
* **MicroPython/CircuitPython board**, e.g.:

  * ESP32 / ESP8266
  * Raspberry Pi Pico / RP2040
  * STM32 Nucleo or Pyboard
* 3.3V power supply
* I²C interface (SCL, SDA)

Default I2C address: `0x1E` (`LIS2MDL_I2C_ADDR` in `lis2mdl/const.py`).

STeaMi releases: V1a, V1b and V1c.

### Wiring Example (ESP32)

| LIS2MDL Pin | ESP32 Pin | Description  |
| ----------- | --------- | ------------ |
| VIN         | 3.3V      | Power supply |
| GND         | GND       | Ground       |
| SDA         | GPIO21    | I²C Data     |
| SCL         | GPIO22    | I²C Clock    |

Example setup:

```python
from machine import I2C, Pin
from lis2mdl import LIS2MDL

i2c = I2C("I2CINT")
mag = LIS2MDL(i2c)
```

## Quick start

### Read magnetic field

```python
x, y, z = mag.magnetic_field_ut()
print("Magnetic field (µT):", x, y, z)
```

### Get heading (flat orientation)

```python
heading = mag.heading_flat_only()
print("Heading: {:.1f}° {}".format(heading, mag.direction_label(heading)))
```

The heading is in degrees, **clockwise from north**, in `[0, 360)` (never exactly 360).
It is measured with the board flat, screen up: the top edge of the screen (the edge with the
USB connector, which is on the back of the board) is the pointing direction. North is 0°,
east 90°, south 180°, west 270°.
It is computed as `atan2(-x, y)` on the calibrated X and Y axes, so run a calibration first
(see below).

`direction_label()` uses sectors centred on each point: `"N"` covers 337.5° to 22.5°,
`"NE"` 22.5° to 67.5°, and so on.

### With tilt compensation

Pass a function returning the ISM330DL acceleration `(ax, ay, az)` in g (screen up and flat,
it reads about `(0, 0, -1)`):

```python
from ism330dl import ISM330DL

imu = ISM330DL(i2c)
mag.calibrate_minmax_3d(samples=600)  # a 3D calibration is required
heading = mag.heading_with_tilt_compensation(imu.acceleration_g)
```

`heading_from_vectors_tilt(x, y, z, ax, ay, az)` does the same from values already read.
The tilt-compensated heading uses the same convention as `heading_flat_only()` and gives exactly
the same value when the board is flat. It is nan when the acceleration is zero.

* It needs a **3D calibration** (`calibrate_minmax_3d()`, or the calibration of the board config).
  `calibrate_minmax_2d()` leaves Z uncalibrated, in raw LSB, and the tilt-compensated heading is
  then meaningless.
* It is valid up to about 60° of tilt. Near vertical, the heading of the top of the screen is not
  defined. The accelerometer noise adds a few degrees: `set_heading_filter()` smooths it.
* The sign of the LIS2MDL Z axis (`_MAG_Z_SIGN = -1`) was measured on a V1c on 2026-11-28
  (MPY#344). With a 15 s min/max calibration, the tilted heading stayed within 6° of the flat one
  in roll and 11° in pitch.

## Examples

| Example                      | Description |
|-----------------------------|-------------|
| basic_read.py               | Read the raw magnetic field (X, Y, Z), its strength \|B\| in microtesla and the temperature every 500 ms. Simplest entry point to the LIS2MDL driver. |
| calibrate_2d.py             | Interactive 2D hard-iron calibration. The user rotates the board flat to compute offsets using `calibrate_minmax_2d()`, then evaluates calibration quality with `calibrate_quality()`. |
| tilt_compensated_heading.py | Tilt-compensated heading using both magnetometer and accelerometer. Combines `heading_with_tilt_compensation()` from LIS2MDL with acceleration data from the ISM330DL driver. **Dependency: `ism330dl` driver required.** |
| metal_detector.py           | Detect nearby metal objects by monitoring magnetic field magnitude changes. Displays an intensity bar and triggers a buzzer with stronger beeps for stronger disturbances. **Dependency: board PWM/buzzer support required, no extra driver needed.** |
| door_sensor.py              | Detect door open/close using a magnet. Compares live magnetic field magnitude to a closed-door baseline and prints state changes with timestamps. |
| field_logger.py             | Log magnetic field (X, Y, Z) and temperature to a CSV file every second for 60 seconds. The file is written to DAPLink flash and can be read later over USB mass storage. **Dependency: `daplink_flash` driver/module required (`set_filename`, `write_line`).** |
| field_map.py                | Real-time spatial magnetic field mapping. Displays X, Y, Z, field magnitude, and min/max tracking for each axis while the board is moved around. |
| low_power_one_shot.py       | Energy-efficient sampling example. Uses `power_off()` between readings and `read_one_shot()` every 10 seconds, then prints X, Y, Z, \|B\| and the temperature. |
| magnet_compass.py           | Minimal console compass: a 3D calibration, then the heading and its direction label every 100 ms. Useful for basic orientation demos. |
| magnet_fieldForce.py        | Print the magnetic field strength \|B\| in µT every 100 ms, without calibration. Useful for observing magnetic disturbances and relative field changes. |
| compass_display.py | Flat compass: a 2D calibration, then the heading and its direction on the console and as a graphical compass on the board screen. **Dependency: `steami` (`Screen`) and `steami_screen` required.** |

## API

| Method                             | Description                    |
| ---------------------------------- | ------------------------------ |
| `magnetic_field_raw()`                | Raw sensor values (int16)      |
| `magnetic_field_ut()`                 | Magnetic field in µT           |
| `calibrated_field()`    | Calibrated and normalized data |
| `heading_flat_only()`              | Flat compass heading (clockwise from north) |
| `heading_with_tilt_compensation()` | Tilt-compensated heading (needs a 3D calibration) |
| `heading_from_vectors_tilt()` | Same, from a field and an acceleration already read |
| `temperature()`             | Read relative temperature      |
| `power_on()` / `power_off()`      | Power management               |
| `soft_reset()` / `reboot()`        | Sensor reset functions         |

### Calibration

Calibration is essential to obtain accurate compass readings.
The driver provides **automated routines** for both 2D (flat) and 3D calibration.

#### 2D Calibration (Flat)

Rotate the board **horizontally** in all directions:

```python
mag.calibrate_minmax_2d(samples=300)
```

#### 3D Calibration (Full)

Rotate the board **in all orientations**:

```python
mag.calibrate_minmax_3d(samples=600)
```

Both routines are all or nothing: the offsets and scales only change once
every sample was read. A failed read raises `OSError` and `samples < 1` raises
`ValueError`, with the previous calibration kept (the Arduino driver returns
`false` in both cases).

#### Check that the board was turned enough

`unturned_axis()` returns the first axis (`"X"`, `"Y"` or `"Z"`) whose range
after the last calibration (2 x scale) is under `MIN_CALIBRATION_RANGE_LSB`
(200 LSB, about 30 uT, the threshold of
`SteamiConfig.unturned_magnetometer_axis()`) or is NaN, and `None` when every
axis is plausible. After `calibrate_minmax_2d()`, which leaves Z unchanged,
check X and Y only with `flat=True` (Arduino: `unturnedAxis()`, `'\0'` when
every axis is plausible).

```python
mag.calibrate_minmax_3d()
if mag.unturned_axis():
    print("An axis was not turned enough: reset the board and try again.")
```

#### Apply and test calibration

```python
print("Calibration:", mag.read_calibration())
quality = mag.calibrate_quality()
print("Quality metrics:", quality)
```

#### Reset calibration

```python
mag.calibrate_reset()
```

### Configuration Examples

#### Output rate and power

```python
mag.set_odr(50)            # 50 Hz
mag.set_low_power(True)    # Enable low-power mode
```

#### Enable digital low-pass filter

```python
mag.set_low_pass(True)
```

#### Configure declination and heading offset

```python
mag.set_declination(1.5)       # Magnetic declination (°)
mag.set_heading_offset(-5.0)   # Align physical 0°
```

#### Block data update (BDU)

```python
mag.set_bdu(True)
```

### Heading Filtering

You can apply a **smoothing filter** on the heading angle to stabilize the readings:

```python
mag.set_heading_filter(alpha=0.2)  # Light smoothing
```

* `alpha = 0.0` → no filter
* `alpha = 0.1–0.3` → medium smoothing
* `alpha = 1.0` → very heavy smoothing

### Diagnostics & Debug

#### Read sensor ID

```python
print("WHO_AM_I:", hex(mag.read_who_am_i()))
```

Expected value: `0x40`

#### Read temperature (approximate)

```python
print("Temperature (°C):", mag.temperature())
```

#### Check data readiness

```python
if mag.data_ready():
    print("New magnetic data available!")
```

#### Dump consecutive registers

```python
regs = mag.read_registers(0x60, 12)
print("Register dump:", regs)
```

## References

* [STMicroelectronics LIS2MDL Datasheet](https://www.st.com/resource/en/datasheet/lis2mdl.pdf)
* [MicroPython Documentation](https://docs.micropython.org/en/latest/library/machine.I2C.html)
