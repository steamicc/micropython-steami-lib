# ISM330DL MicroPython Driver

MicroPython driver for the **STMicroelectronics ISM330DL** 6-axis IMU.

The ISM330DL integrates:

* a **3-axis accelerometer**
* a **3-axis gyroscope**

This driver provides a simple API to configure the sensor and read motion data using **I²C**.

## Features

* I²C communication
* device identification (`WHO_AM_I`)
* accelerometer configuration
* gyroscope configuration
* raw sensor readings
* converted physical units
* board orientation reading
* accelerometer bias offset correction
* board rotation reading
* temperature reading
* data-ready status helpers
* power-down mode

## Hardware

| Sensor        | Range                              | Unit      |
| ------------- | ---------------------------------- | --------- |
| Accelerometer | ±2g / ±4g / ±8g / ±16g             | g         |
| Gyroscope     | ±125 / ±250 / ±500 / ±1000 / ±2000 | degrees/s |
| Temperature   | internal sensor                    | °C        |

STeaMi releases: V1a, V1b and V1c.

### I2C address

The sensor can use two I²C addresses depending on the **SA0 pin**:

| SA0 | Address |
| --- | ------- |
| 0   | `0x6A`  |
| 1   | `0x6B`  |

The STeaMi board uses **0x6B** (default).

## Quick start

```python
from machine import I2C
from ism330dl import ISM330DL

i2c = I2C("I2CINT")

imu = ISM330DL(i2c)

ax, ay, az = imu.acceleration_g()
gx, gy, gz = imu.gyroscope_dps()
temp = imu.temperature()

print("Accel:", ax, ay, az)
print("Gyro :", gx, gy, gz)
print("Temp :", temp)
```

## Examples

The repository provides several example scripts:

| Example                 | Description                                       |
| ----------------------- | ------------------------------------------------- |
| `basic_read.py`         | Simple sensor readout                             |
| `static_orientation.py` | Detect device orientation using the accelerometer |
| `motion_orientation.py` | Detect rotation using the gyroscope               |
| `spirit_level.py`       | Interactive digital bubble level on the board screen (`steami.Screen`)|
| `maze_game.py`          | Tilt-controlled maze game with score on the board screen (`steami.Screen`)|
| `falling_blocks.py`     | Tilt-controlled falling-block puzzle with score on the board screen (`steami.Screen`)|

## API

### Initialization

```python
imu = ISM330DL(i2c)
```

The constructor verifies `WHO_AM_I`, resets the sensor, starts it at 104 Hz, ±2 g and ±250 dps,
then waits for the gyroscope to settle (99 ms at 104 Hz), which also covers the
accelerometer's 20 ms.

After a change of full scale (`configure_accel()`), the output registers keep the previous
sample for one period (about 10 ms at 104 Hz), and a read in that window applies the new
sensitivity to it. Wait two periods before the first read.

### Accelerometer

#### Raw data

```python
imu.acceleration_raw()
```

Returns:

```
(x, y, z)
```

16-bit raw values.

#### Acceleration in g

```python
imu.acceleration_g()
```

Example:

```
(0.01, -0.02, 0.99)
```

#### Acceleration in m/s²

```python
imu.acceleration_ms2()
```

#### Board orientation

```python
imu.orientation()
```

#### Accelerometer calibration

The driver supports accelerometer bias correction using per-axis offsets.

#### Set offsets

```python
imu.set_accel_offset(ox=0.01, oy=-0.02, oz=0.03)
```

#### Get offsets
```python
imu.get_accel_offset()
# -> (0.01, -0.02, 0.03)
```

#### Notes on persistent calibration (STeaMi)

On the STeaMi board, accelerometer calibration can be stored using
`steami_config` and automatically applied at startup:

```python
from steami_config import SteamiConfig
from daplink_bridge import DaplinkBridge

config = SteamiConfig(DaplinkBridge(i2c))
config.load()

imu = ISM330DL(i2c)
config.apply_accelerometer_calibration(imu)
```

### Gyroscope

#### Raw data

```python
imu.gyroscope_raw()
```

#### Angular velocity in degrees per second

```python
imu.gyroscope_dps()
```

Example:

```
(0.5, -0.3, 1.2)
```

#### Angular velocity in radians per second

```python
imu.gyroscope_rads()
```

#### Motion detection

```python
imu.motion()
```

### Temperature

```python
imu.temperature()
```

Example:

```
26.3
```

### Configuration

#### Accelerometer

```python
imu.configure_accel(odr, scale)
```

Example:

```python
from ism330dl.const import ACCEL_ODR_104HZ, ACCEL_FS_4G

imu.configure_accel(ACCEL_ODR_104HZ, ACCEL_FS_4G)
```

#### Gyroscope

```python
imu.configure_gyro(odr, scale)
```

Example:

```python
from ism330dl.const import GYRO_ODR_104HZ, GYRO_FS_500DPS

imu.configure_gyro(GYRO_ODR_104HZ, GYRO_FS_500DPS)
```

### Status

```python
imu.status()
```

Returns:

```
{
    "temp_ready": True,
    "gyro_ready": True,
    "accel_ready": True
}
```

### Power Down

```python
imu.power_off()
```

Stops accelerometer and gyroscope.

```python
imu.power_on()
```

Restores the previous configuration. Waits for the gyroscope to settle (99 ms at 104 Hz)
before returning.

After leaving power-down the gyroscope output is not valid right away. The constructor,
`power_on()` and `configure_gyro()` (when it leaves power-down) wait, so the first gyroscope read
is valid; changing the range or the rate of a running gyroscope does not wait. The wait depends
on the rate:

| ODR (Hz) | 12.5 | 26 | 52 | 104 | 208 | 416 | 833 | 1660 |
| -------- | ---- | -- | -- | --- | --- | --- | --- | ---- |
| Wait (ms) | 260 | 186 | 128 | 99 | 140 | 145 | 155 | 300 |

For each rate it is the longer of the turn-on time plus the discarded samples from ST application
note AN5125 (ISM330DLC, tables 17 and 18: 70 ms plus the discarded samples), or the transient
measured on a STeaMi V1c after a restart right after `power_off()` (the worst case) plus 15 %.
