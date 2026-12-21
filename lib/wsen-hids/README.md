# WSEN-HIDS MicroPython Driver

MicroPython driver for the **Würth Elektronik WSEN-HIDS** humidity and temperature sensor.

The driver provides an easy-to-use API for reading **relative humidity** and **temperature** using the sensor’s **I²C interface**.

The implementation is designed for **MicroPython** and integrates with the **STeaMi ecosystem**.

> **Not in the firmware.** The STeaMi MicroPython firmware does not include this driver: only the V1a and V1b boards have this chip. On these boards, the tools (Python editor, wiki, Vittascience, board preparation) install its `.mpy` files from the release into `/flash/lib/`. Without them, `steami` reports E21 once and goes on.

## Features

* I²C communication
* Relative humidity measurement
* Temperature measurement
* One-shot measurement mode
* Continuous measurement mode
* Configurable internal averaging
* Heater control
* Calibration handling
* Data-ready status helpers

## Hardware

This driver targets:

**WSEN-HIDS – 2525020210001**

Main characteristics:

| Parameter            | Value             |
| -------------------- | ----------------- |
| Interface            | I²C               |
| Default I²C address  | `0x5F`            |
| Humidity range       | 0–100 %RH         |
| Temperature range    | −40 °C to +120 °C |
| Humidity accuracy    | ±1.8 %RH          |
| Temperature accuracy | ±0.2 °C           |

STeaMi releases: V1a and V1b (the V1c has a BME280 instead).

## Quick start

```python
from machine import I2C
from time import sleep
from wsen_hids import WSEN_HIDS

i2c = I2C("I2CINT")

sensor = WSEN_HIDS(i2c)

while True:
    humidity, temperature = sensor.read()

    print("Humidity: {:.2f} %RH".format(humidity))
    print("Temperature: {:.2f} °C".format(temperature))

    sleep(1)
```

## Examples

The `examples/` directory provides practical scripts demonstrating how to use the WSEN-HIDS sensor in different scenarios.

### Overview

| Example | Description |
|--------|------------|
| `continuous_mode.py` | Continuous measurement mode: sensor runs continuously and values are read periodically |
| `humidity_temperature.py` | Beginner-friendly example: perform a single read and print humidity and temperature |
| `comfort_monitor.py` | Read every 2 seconds and display a comfort indicator (`Dry`, `Comfortable`, `Humid`) based on humidity |
| `dew_point.py` | Compute and display dew point using temperature and humidity (Magnus formula) |
| `heater_demo.py` | Demonstrate the built-in heater: compare readings before and after enabling it |
| `low_power_sampling.py` | Low-power sampling: one-shot every 10 s with `power_off()` between reads. Requires MicroPython firmware >= v0.1.0 (#238) |

The data logger and the humidity alert live in the sample repository:
<https://github.com/steamicc/micropython-steami-sample/tree/main/examples/wsen-hids>.

## API

### Initialization

```python
sensor = WSEN_HIDS(i2c)
```

Optional parameters:

```python
sensor = WSEN_HIDS(
    i2c,
    address=0x5F,
    check_device=True,
    enable_bdu=True,
)
```

#### `device_id()`

Read the device identification register.

```python
sensor.device_id()
```

**Returns:** `int` — Device ID (`WHO_AM_I` register value)

#### `enable_bdu(enable=True)`

Enable or disable Block Data Update (BDU).

```python
sensor.enable_bdu(enable=True)
```

When enabled, output registers are not updated until both high and low bytes are read. Recommended to avoid reading inconsistent data.

### Reading Measurements

#### Combined reading

```python
humidity, temperature = sensor.read()
```

The Arduino `ReadResult` struct has the same values in the other order
(`temperature`, `humidity`): unpack by name when porting code.

#### Humidity only

```python
humidity = sensor.humidity()
```

#### Temperature only

```python
temperature = sensor.temperature()
```

#### Measurement behavior

After initialization, the sensor is in **power-down** with ODR = 00: the driver clears `CTRL_2` (a latched `ONE_SHOT` bit, the heater) and `CTRL_1` (a running continuous mode) left by a previous program, since a soft reset of the MCU does not power-cycle the sensor.
If `read()`, `humidity()`, or `temperature()` are called while the sensor is not in continuous mode, the driver **automatically takes a single measurement** (as `read_one_shot()` does) to ensure fresh data is returned.

```python
humidity, temperature = sensor.read()
```

Continuous measurements can be enabled with:

```python
sensor.set_continuous(WSEN_HIDS.ODR_1_HZ)
```

### One-Shot Measurement

Take a single measurement:

```python
# Default timeout (200 ms)
humidity, temperature = sensor.read_one_shot()
```

`read_one_shot()` wakes the sensor in continuous mode at 12.5 Hz, waits for one new sample, reads it, then puts `CTRL_1` back as it was (power-down after initialization). It does not use the `CTRL_2.ONE_SHOT` bit: on the STeaMi V1a/V1b this bit stays at 1 and no data is ever reported ([#425](https://github.com/steamicc/micropython-steami-lib/issues/425)), while continuous mode works. The [Arduino driver](https://github.com/steamicc/arduino-steami-lib/tree/main/lib/wsen-hids) also uses continuous mode. One sample takes up to 80 ms at 12.5 Hz.

`trigger_one_shot()` still writes `CTRL_2.ONE_SHOT` without waiting, for experiments with the chip; on the STeaMi V1a/V1b it gives no data.

You can specify a timeout:

```python
sensor.read_one_shot(timeout_ms=500)
```

### Continuous Measurement Mode

Start continuous measurements:

```python
sensor.set_continuous(WSEN_HIDS.ODR_1_HZ)
```

Available output data rates:

```python
WSEN_HIDS.ODR_ONE_SHOT
WSEN_HIDS.ODR_1_HZ
WSEN_HIDS.ODR_7_HZ
WSEN_HIDS.ODR_12_5_HZ
```

Return to one-shot mode:

```python
sensor.set_one_shot_mode()
```

### Averaging Configuration

Configure internal measurement averaging for **temperature and humidity**:

```python
sensor.set_average(avg_t=WSEN_HIDS.AVG_16, avg_h=WSEN_HIDS.AVG_16)
```

Available options. A constant is named after the number of temperature
samples; the same code averages twice as many humidity samples:

| Constant | Code | Temperature samples | Humidity samples |
|----------|------|---------------------|------------------|
| `AVG_2`   | 0 | 2   | 4   |
| `AVG_4`   | 1 | 4   | 8   |
| `AVG_8`   | 2 | 8   | 16  |
| `AVG_16`  | 3 | 16  | 32  |
| `AVG_32`  | 4 | 32  | 64  |
| `AVG_64`  | 5 | 64  | 128 |
| `AVG_128` | 6 | 128 | 256 |
| `AVG_256` | 7 | 256 | 512 |

**Defaults** (AV_CONF = 0x1B, 16 temperature and 32 humidity samples):

```python
AVG_T_DEFAULT = AVG_16
AVG_H_DEFAULT = AVG_16
```

**Notes:**

* The same averaging constants (`AVG_*`) are used for both temperature and humidity
* Temperature (AV_CONF bits 5:3) and humidity (bits 2:0) are set separately; for one code, humidity averages twice as many samples
* Higher averaging improves noise performance but increases conversion time

### Power Management

The driver provides basic power control methods:

```python
sensor.power_off()
```

Disables the sensor by clearing the PD bit.

```python
sensor.power_on()
```

Re-enables the sensor (restores active mode).

```python
sensor.reboot()
```

Reloads internal memory and calibration data from non-volatile memory.

### Heater Control

The sensor contains an internal heater to help remove condensation. It is
driven by the `HEATER` bit (bit 1) of `CTRL_2`; the other bits of `CTRL_2`
are left as they are, and bits 2 to 6 stay at 0 (reserved).

Enable heater:

```python
sensor.enable_heater(True)
```

Disable heater:

```python
sensor.enable_heater(False)
```

Measurements should **not be taken while the heater is active**.

### Status Helpers

Check measurement readiness:

```python
sensor.data_ready()
sensor.humidity_ready()
sensor.temperature_ready()
```

These helpers read the **STATUS register** and indicate when fresh data is available.

### Calibration

The driver automatically reads the sensor’s **factory calibration coefficients** during initialization and applies the conversion formulas internally.

Additional calibration methods are available:

```python
sensor.set_temp_offset(offset_c)
sensor.calibrate_temperature(ref_low, measured_low, ref_high, measured_high)
```

No calibration is required for basic usage.
