# SCD4x MicroPython Driver

MicroPython driver for the **Sensirion SCD40, SCD41 and SCD43** sensors: CO2 concentration, temperature and relative humidity, over I2C.

> **Not in the firmware.** The sensor is an external module, so the STeaMi MicroPython firmware does not include this driver. Install it once from the release (`mpremote`, with the network):
>
> ```bash
> mpremote mip install github:steamicc/micropython-steami-lib/lib/scd4x
> ```

> **Not tried on a sensor yet.** The driver follows the datasheet and is tested against a simulated sensor only ([#876](https://github.com/steamicc/micropython-steami-lib/issues/876)).

## Features

* CO2 in ppm, temperature in °C, relative humidity in %RH
* Periodic measurements every 5 s, or every 30 s with less energy
* Single measurement on demand (SCD41 and SCD43)
* Checksum of every word
* Compensation of the CO2 value by air pressure or altitude
* Forced calibration on a known concentration, automatic self-calibration
* Serial number, variant and self test
* Errors as `OSError` subclasses

## Hardware

| | SCD40 | SCD41 | SCD43 |
| --- | --- | --- | --- |
| Specified CO2 range | 400 to 2000 ppm | 400 to 5000 ppm | 400 to 5000 ppm |
| CO2 accuracy | ±(50 ppm + 5 %) | ±(50 ppm + 2.5 %) up to 1000 ppm, ±(50 ppm + 3 %) up to 2000 ppm, ±(40 ppm + 5 %) above | ±(30 ppm + 3 %) |
| Single measurement, sleep | no | yes | yes |

The percentages are of the reading. The CO2 repeatability is ±10 ppm, and the value takes about 60 s to follow 63 % of a sudden change.

### I2C address

`0x62`, fixed.

### Wiring

The sensor is not on the board. Plug the module into the Qwiic port: it is on the external bus, `I2C("I2CEXT")`, not on the bus of the on-board sensors.

The sensor draws peaks of 175 mA (205 mA at most) at 3.3 V, and 15 mA on average with a measurement every 5 s. An unstable supply disturbs the measurement.

## Quick start

```python
from time import sleep

from machine import I2C
from scd4x import SCD4X

sensor = SCD4X(I2C("I2CEXT"))
sensor.set_continuous()

while True:
    co2, temperature, humidity = sensor.read()
    print(co2, "ppm", temperature, "C", humidity, "%RH")
    sleep(5)
```

The first `read()` waits for the first measurement, about 5 s.

## Examples

| Example | Description |
| --- | --- |
| `read_co2.py` | Print the three values every 5 s |
| `stability_test.py` | First test of a sensor: one hour, a CSV line every 30 s |

```bash
mpremote mount lib/scd4x run lib/scd4x/examples/read_co2.py
```

## API

### Initialization

```python
sensor = SCD4X(i2c, address=0x62)
```

A reset of the board does not reset the sensor. The constructor stops the measurements left by a previous program (500 ms), wakes the sensor up if it sleeps, then reads its serial number and its variant.

* `device_id()`: the variant, `VARIANT_SCD40` (0), `VARIANT_SCD41` (1) or `VARIANT_SCD43` (5) of `scd4x.const`
* `serial_number()`: 48-bit integer
* `self_test()`: `True` if the sensor finds no malfunction; it takes 10 s

### Measurements

* `read()`: `(co2_ppm, temperature_c, humidity_rh)`
* `co2_ppm()`, `temperature()`, `humidity()`: one value of `read()`
* `data_ready()`: `True` when a new measurement waits in the sensor

The sensor gives each measurement once. The driver keeps the last one, so in a periodic mode several calls in the same period return the same measurement without waiting. When the next one is late, `read()` waits for two more periods (10 s, or 60 s), then raises `SCD4XTimeout` instead of repeating an old value: at least three periods after the last measurement.

A sensor that loses its supply comes back idle, without the settings that were not saved. In a periodic mode, every `read()` then raises `SCD4XTimeout` until you call `set_continuous()` again.

Without a periodic mode, `read()` takes a single measurement, and so do `co2_ppm()`, `temperature()` and `humidity()`: 5 s each. Call `read()` once to get the three values. To repeat measurements, call `set_continuous()` first: single measurements in a row disturb the automatic self-calibration (see [below](#single-measurement-scd41-scd43)).

### Periodic measurements

```python
from scd4x.const import PERIOD_30_S

sensor.set_continuous()              # every 5 s
sensor.set_continuous(PERIOD_30_S)   # every 30 s, 3.2 mA on average instead of 15
sensor.stop_continuous()             # back to idle, 500 ms
```

While it measures, the sensor accepts only the reads, `stop_continuous()`, `set_ambient_pressure_hpa()` and `ambient_pressure_hpa()`. The other methods raise `SCD4XStateError`: call `stop_continuous()` first.

### Single measurement (SCD41, SCD43)

```python
co2, temperature, humidity = sensor.read_one_shot()   # waits 5 s

sensor.trigger_one_shot()                             # does not wait
while not sensor.data_ready():
    pass                                              # do something else
co2, temperature, humidity = sensor.read()
```

An SCD40 raises `SCD4XNotSupported`. After an error, the measurement is lost and the next `read()` takes a new one.

The automatic self-calibration, on by default, is made for **one single measurement every 5 minutes**: the sensor counts each one as 5 minutes, whatever the real interval. With a shorter interval:

* it corrects the CO2 value too often. With a measurement every 5 s, the first correction (44 h, 528 measurements) comes after 44 minutes and the next ones (156 h) every 2 h 36 min: the lowest value of that short time becomes 400 ppm, even in a room full of people;
* its memory wears faster, in proportion.

So for measurements closer than 5 minutes, use `set_continuous()`, or turn the self-calibration off with `set_auto_calibration(False)`. With another interval, you can also change the [periods](#co2-calibration), but this does not reduce the wear.

### Power

* `power_off()`: stop the measurements, then sleep. An SCD40 has no sleep command and stays idle. The automatic self-calibration does not work with single measurements separated by a sleep (or by a cut of the supply): use `force_calibration()`.
* `power_on()`: wake up, idle. The operation guide asks to discard the first measurement after a wake-up.

### Compensation of the CO2 value

The CO2 value depends on the air pressure. Give one of the two:

* `set_ambient_pressure_hpa(pressure_hpa)`, `ambient_pressure_hpa()`: 700 to 1200 hPa, 1013 by default. It is allowed while measuring, and replaces the altitude. The BME280 of the V1c can give it. The getter returns the setting: the sensor does not measure the pressure.
* `set_altitude_m(altitude_m)`, `altitude_m()`: 0 to 3000 m, 0 by default.

### Temperature correction

Two corrections exist, and they add up:

* `set_self_heating_offset(offset_c)`, `self_heating_offset()`: setting **of the sensor**, 0 to 20 °C, 4 by default. The sensor **subtracts** it from the temperature and corrects the humidity too. Prefer this one. New offset = sensor temperature − reference temperature + previous offset, once the temperature is stable in the final assembly.
* `set_temp_offset(offset_c)` and `calibrate_temperature(ref_low, measured_low, ref_high, measured_high)`: the correction **of the driver**, as in the other drivers of this library. It is **added** to the temperature only, and each call replaces the previous one.

Neither changes the CO2 value.

### CO2 calibration

* `force_calibration(reference_ppm)`: calibrate on a known concentration, 400 to 5000 ppm; returns the correction in ppm
* `set_auto_calibration(enabled)`, `auto_calibration()`: automatic self-calibration, on by default
* `set_auto_calibration_target_ppm(reference_ppm)`, `auto_calibration_target_ppm()`: 400 ppm by default
* `set_auto_calibration_periods(initial_h, standard_h)`, `auto_calibration_periods()`: 44 and 156 h by default, multiples of 4 (SCD41 and SCD43). With single measurements, give `wanted hours × 5 / interval in minutes`: half the hours for one measurement every 10 minutes, five times the hours for one every minute

### Settings kept in the sensor

* `save_settings()`: keep the self-heating offset, the altitude and the self-calibration settings when the sensor is switched off. The memory takes 2000 writes at least: call it once after a change, never in a loop.
* `reboot()`: reload the saved settings
* `factory_reset()`: erase the settings and every CO2 calibration

### Errors

All derive from `SCD4XError`, an `OSError` (`scd4x.exceptions`):

| Class | Cause |
| --- | --- |
| `SCD4XNotFound` | no sensor at the address |
| `SCD4XCommunicationError` | refused transfer or bus error |
| `SCD4XCRCError` | wrong checksum |
| `SCD4XTimeout` | no measurement in time |
| `SCD4XStateError` | the sensor is measuring or asleep |
| `SCD4XNotSupported` | command that an SCD40 does not have |
| `SCD4XCalibrationError` | forced calibration without previous measurements |

A value out of range raises `ValueError`.

## Calibration in practice

The **automatic self-calibration** takes the lowest CO2 value of the period (156 h of measurement by default, about one week in a periodic mode) as fresh air at 400 ppm. With single measurements, the period depends on [their interval](#single-measurement-scd41-scd43). It needs at least 3 minutes of fresh air each week, and counts only runs of 4 hours or more. In a room that is never aired out, or with a sensor used for one-hour activities, turn it off and calibrate by hand:

```python
sensor.set_auto_calibration(False)
sensor.save_settings()
```

**Forced calibration**: put the sensor in air of a known and stable concentration (outside, or next to a reference instrument), set the pressure or the altitude, measure for more than 3 minutes, then:

```python
sensor.stop_continuous()
correction = sensor.force_calibration(420)   # ppm around the sensor
```

The sensor keeps this calibration by itself. Do not repeat it more than once every 4 hours: each one wears the memory. Wait 5 days after the module was soldered.

## Timing on the bus

What the datasheet says, and what the driver does:

* **Delay after each command.** Every command has an execution time (1 ms to 10 s). No other command, and no read of the answer, is allowed before its end. The driver always waits.
* **Refusals (NACK).** The sensor refuses a read of the measurement when it has no new one, so the driver asks `data_ready()` first. It does not answer in the 500 ms after a stop, and never acknowledges the wake-up command: the driver ignores that one.
* **Clock stretching.** The datasheet does not mention it. The driver does not count on it; the I2C bus of MicroPython would accept up to 50 ms.
* **Speed.** 400 kHz at most, the default of `machine.I2C`.

## Limitations

* If the board restarts during a single measurement (5 s) or a self test (10 s), the sensor may not answer yet: run the program again.
* The single measurement of temperature and humidity alone (`measure_single_shot_rht_only`) is not in the driver.

## Testing

```bash
make test-scd4x                  # board on PORT, sensor on the Qwiic port
```

The mock tests use a simulated sensor (`tests/fake_machine/scd4x_sensor.py`) that checks the delays, the checksums and the commands allowed in each mode. The hardware tests are skipped without a sensor. They save nothing in it.

## References

* [SCD4x datasheet](https://sensirion.com/resource/datasheet/scd4x), version 1.7, April 2025
* [Sensor Operation Guide for SCD4x](https://sensirion.com/media/documents/9D6E378D/6AC75EB6/CD_AN_Sensor_Operation_Guide_D1.pdf), version 1, October 2026
