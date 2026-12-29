# BME280 MicroPython Driver

MicroPython driver for the **Bosch BME280** combined pressure, humidity, and temperature sensor.

This driver provides a simple API to read **pressure**, **humidity**, and **temperature** over **I2C**.

The BME280 is a high-precision environmental sensor suitable for applications such as:

* weather monitoring
* indoor air quality
* altimetry support
* environmental sensing

## Features

* I2C communication
* device identification
* pressure measurement (hPa)
* temperature measurement (C)
* relative humidity measurement (%RH)
* one-shot acquisition (forced mode)
* continuous measurement mode (normal mode)
* configurable oversampling (temperature, pressure, humidity)
* configurable IIR filter
* configurable standby time
* data-ready status helpers
* sleep mode (power off)
* soft reset and full reset with recalibration
* temperature offset calibration
* two-point temperature calibration

## Hardware

| Feature                | Value                   |
| ---------------------- | ----------------------- |
| Pressure range         | 300 hPa - 1100 hPa     |
| Pressure resolution    | 0.18 Pa (20-bit ADC)   |
| Temperature range      | -40 C to +85 C         |
| Temperature resolution | 0.01 C                 |
| Humidity range         | 0 - 100 %RH            |
| Humidity resolution    | 0.008 %RH (16-bit ADC) |
| Interface              | I2C / SPI              |
| Chip ID                | 0x60                    |

STeaMi releases: V1c (the V1a and V1b have a WSEN-HIDS and a WSEN-PADS instead).

### I2C address

The sensor can use two I2C addresses depending on the **SDO pin**:

| SDO    | Address |
| ------ | ------- |
| GND    | `0x76`  |
| VDDIO  | `0x77`  |

The default address used by the driver is **0x76**.

## Quick start

```python
from machine import I2C
from time import sleep
from bme280 import BME280

i2c = I2C("I2CINT")

sensor = BME280(i2c)

while True:
    temperature, pressure, humidity = sensor.read_one_shot()

    print("T:", temperature, "C")
    print("P:", pressure, "hPa")
    print("H:", humidity, "%RH")
    print()

    sleep(1)
```

## Examples

| Example                | Description                                                  |
| ---------------------- | ------------------------------------------------------------ |
| `basic_reader.py`      | Read temperature, pressure, and humidity                     |
| `altitude.py`          | Altitude above sea level and since start, from the pressure  |
| `comfort_zone.py`      | Classify the room comfort from temperature and humidity      |
| `dew_point_monitor.py` | Dew point with a warning when condensation risk is high      |

The weather station, which logs to the file of the USB disk, lives in the sample repository:
<https://github.com/steamicc/micropython-steami-sample/tree/main/examples/bme280>.

## API

### Initialization

```python
sensor = BME280(i2c)
```

Optional custom address:

```python
sensor = BME280(i2c, address=0x77)
```

The constructor verifies the chip ID, waits for NVM calibration data to be ready, reads factory trimming parameters, and applies a default configuration (1x oversampling, filter off, standby 0.5 ms, sleep mode). The sensor keeps its settings when the board restarts: nothing is left of the previous program.

### Measurements

#### Read all channels

```python
temperature, pressure, humidity = sensor.read()
```

Returns a tuple of `(temperature_c, pressure_hpa, humidity_rh)`.

The Arduino `ReadResult` struct has the same values in another order
(`temperature`, `humidity`, `pressure`): unpack by name when porting code.

#### Temperature

```python
sensor.temperature()
```

Returns the temperature in **degrees Celsius**.

#### Pressure

```python
sensor.pressure_hpa()
```

Returns the pressure in **hPa**.

#### Humidity

```python
sensor.humidity()
```

Returns the relative humidity in **%RH**.

#### One-shot measurement

```python
temperature, pressure, humidity = sensor.read_one_shot()
```

Triggers a forced measurement, waits for completion, and returns all three channels.

#### Trigger forced measurement

```python
sensor.trigger_one_shot()
```

Triggers a single forced measurement. Poll `data_ready()` for completion, then read values with `temperature()`, `pressure_hpa()`, `humidity()`, or `read()`.

#### Continuous measurements

```python
from bme280.const import FILTER_4, STANDBY_125_MS

sensor.set_iir_filter(FILTER_4)
sensor.set_continuous(standby=STANDBY_125_MS)
```

The sensor then measures on its own, with this pause between two measurements, and the methods above return the last one. The first reading waits for the first measurement (up to 10 ms with the default oversampling). The filter and the standby time can be changed at any time: the driver puts the sensor to sleep for the write, then starts the measurements again. `power_off()` stops them.

#### Altitude

```python
alt = sensor.altitude()
```

Returns the estimated altitude in **meters** using the ICAO barometric formula.

The first parameter is the sea-level reference pressure in hPa, as in Arduino
`altitude(seaLevelHpa)` and `steami.Pressure.altitude()`:

```python
alt = sensor.altitude(1020.0)
```

Without it, the `sea_level_pressure_hpa` attribute is used (default: 1013.25 hPa),
which can be adjusted once for your location:

```python
sensor.sea_level_pressure_hpa = 1020.0
```

You can also pass an already-read pressure value to avoid a redundant I2C read:

```python
temperature, pressure, humidity = sensor.read()
alt = sensor.altitude(pressure_hpa=pressure)
```

A sea-level pressure that is not positive raises `ValueError` (Arduino returns NAN).

#### Dew Point

```python
dp = sensor.dew_point()
```

Returns the dew point temperature in **degrees Celsius**, computed from the current temperature and humidity using the Magnus formula.

To compute the dew point from values already read, without a new measurement, use the static helper `dew_point_from(temperature_c, humidity_pct)` (Arduino `dewPointFrom()`):

```python
temperature, pressure, humidity = sensor.read()
dp = BME280.dew_point_from(temperature, humidity)
```

It uses the same Magnus constants as `dew_point()` (17.625 and 243.04 °C). A humidity below 0.01 % is clamped to 0.01 %. Out of the formula's domain it returns the same values as Arduino instead of raising `ZeroDivisionError`: `nan` at -243.04 °C, and `inf` when `17.625 - gamma` is zero.

#### Measurement Time

```python
ms = sensor.measurement_time_ms()
```

Returns the maximum measurement time in **milliseconds** (integer, rounded up) based on the current oversampling settings (datasheet section 9.1). The result can be passed directly to `sleep_ms()`. Useful for estimating how long a forced measurement takes:

```python
print("Measurement takes up to", sensor.measurement_time_ms(), "ms")
```

Note: in practice, prefer `read_one_shot()` which handles triggering and waiting automatically.

### Temperature Calibration

The driver supports a software temperature correction on top of the factory trimming. It is applied to `temperature()`, `read()`, and `read_one_shot()`. Pressure and humidity are not changed: their compensation still uses the factory temperature.

#### Temperature offset

Use this method when the sensor temperature is consistently shifted by a fixed offset:

```python
sensor.set_temp_offset(-1.2)
```

This applies a simple correction in degrees Celsius and sets the gain back to `1.0`.

#### Two-point calibration

Use this method to correct both offset and slope from two reference measurements:

```python
sensor.calibrate_temperature(
    ref_low=0.0,
    measured_low=0.8,
    ref_high=50.0,
    measured_high=48.7,
)
```

The driver computes:

```text
gain = (ref_high - ref_low) / (measured_high - measured_low)
offset = ref_low - gain * measured_low
temperature = gain * factory_temperature + offset
```

The measured values must be read without calibration (gain `1.0`, offset `0.0`). A `ValueError` is raised when `measured_low` and `measured_high` are equal.

The `steami_config` library can store the gain and offset under the `bme` key and restore them with `apply_temperature_calibration(sensor)`.

### Data-Ready Status

```python
sensor.data_ready()          # True when all channels are ready
sensor.temperature_ready()   # True when temperature is ready
sensor.pressure_ready()      # True when pressure is ready
sensor.humidity_ready()      # True when humidity is ready
```

### Configuration

#### Oversampling

```python
from bme280.const import OSRS_X2, OSRS_X4, OSRS_X16

sensor.set_oversampling(temperature=OSRS_X2, pressure=OSRS_X16, humidity=OSRS_X4)
```

Available constants: `OSRS_SKIP`, `OSRS_X1`, `OSRS_X2`, `OSRS_X4`, `OSRS_X8`, `OSRS_X16`.

Pass `None` to keep the current setting for a channel.

A channel set to `OSRS_SKIP` is not measured: it reads as `nan`. The pressure and the humidity are computed from the temperature, so all three are `nan` without it.

#### IIR Filter

```python
from bme280.const import FILTER_4

sensor.set_iir_filter(FILTER_4)
```

Available constants: `FILTER_OFF`, `FILTER_2`, `FILTER_4`, `FILTER_8`, `FILTER_16`.

#### Standby Time

```python
from bme280.const import STANDBY_500_MS

sensor.set_standby(STANDBY_500_MS)
```

Available constants: `STANDBY_0_5_MS`, `STANDBY_62_5_MS`, `STANDBY_125_MS`, `STANDBY_250_MS`, `STANDBY_500_MS`, `STANDBY_1000_MS`.

### Modes

#### Sleep mode

```python
sensor.power_off()   # enter sleep mode, stop measurements
sensor.power_on()    # enter normal mode, continuous measurements
```

#### Continuous mode

```python
from bme280.const import STANDBY_125_MS

sensor.set_continuous(standby=STANDBY_125_MS)
```

Enters normal mode with the specified standby time between measurements. If `standby` is `None`, the current standby setting is kept.

### Device Management

#### Device ID

```python
sensor.device_id()   # returns 0x60
```

#### Soft Reset

```python
sensor.soft_reset()
```

Sends the reset command, waits for the NVM reload, re-reads the calibration data, and re-applies the default configuration, as Arduino `softReset()`. The temperature correction set by `set_temp_offset()` or `calibrate_temperature()` is kept.

#### Full Reset

```python
sensor.reset()
```

Same as `soft_reset()`.

## Comparison with other MicroPython BME280 drivers

| Feature | **STeaMi** | **robert-hh** | **Adafruit** | **neliogodoi** | **Pimoroni** | **RandomNerd** |
|---|---|---|---|---|---|---|
| I2C | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| SPI | ❌ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Sleep mode | ✅ | ✅ | ✅ | ❌ | ❌ | ❌ |
| Forced mode | ✅ | ✅ | ✅ | ⚠️ Implicit | ❌ | ❌ |
| Normal mode | ✅ | ✅ | ✅ | ❌ | ⚠️ Fixed | ❌ |
| Oversampling (per channel) | ✅ | ✅ | ✅ | ✅ | ⚠️ Fixed x16 | ⚠️ Constants only |
| IIR filter | ✅ | ❌ | ✅ | ✅ | ⚠️ Fixed x16 | ❌ |
| Standby time | ✅ | ❌ | ✅ | ❌ | ⚠️ Fixed 500ms | ❌ |
| Altitude | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| Sea-level pressure | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ |
| Dew point | ✅ | ✅ | ❌ | ❌ | ❌ | ❌ |
| Soft reset | ✅ | ❌ | ❌ | ❌ | ✅ | ❌ |
| Full reset + recalibration | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| power_off / power_on | ✅ | ❌ | ⚠️ Via mode | ❌ | ❌ | ❌ |
| data_ready | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| read_one_shot | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| set_continuous | ✅ | ❌ | ⚠️ Via mode | ❌ | ❌ | ❌ |
| Integer compensation | ✅ | ✅ | ❌ | ❌ | ❌ | ✅ |
| Measurement time estimate | ✅ | ❌ | ✅ | ❌ | ❌ | ❌ |
| Multi-unit temperature | ❌ | ❌ | ❌ | ✅ C/F/K | ❌ | ❌ |
| BMP280 compatibility | ❌ | ❌ | ❌ | ❌ | ✅ | ❌ |
| Dedicated exceptions | ✅ | ❌ | ❌ | ❌ | ❌ | ❌ |
| Mock test suite | ✅ (60) | ❌ | ❌ | ❌ | ❌ | ❌ |
| Hardware test suite | ✅ (8) | ❌ | ❌ | ❌ | ❌ | ❌ |

Reference implementations:

* [robert-hh/BME280](https://github.com/robert-hh/BME280) — integer compensation, altitude, dew point
* [Adafruit CircuitPython BME280](https://github.com/adafruit/Adafruit_CircuitPython_BME280) — I2C + SPI, basic/advanced split
* [neliogodoi/MicroPython-BME280](https://github.com/neliogodoi/MicroPython-BME280) — configurable oversampling and IIR
* [Pimoroni envirobit](https://github.com/pimoroni/micropython-envirobit) — Micro:bit driver, BMP280 alias
* [RandomNerdTutorials](https://randomnerdtutorials.com/micropython-bme280-esp32-esp8266/) — ESP32/ESP8266 tutorial

## References

* [BME280 Datasheet](https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-bme280-ds002.pdf)
