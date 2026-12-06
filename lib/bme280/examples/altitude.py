"""Estimate the altitude from the air pressure.

Two numbers are printed every second:

* the altitude above sea level, from the international barometric
  formula. It is only as good as SEA_LEVEL_HPA: put the pressure of the
  nearest weather station (reduced to sea level) for a good estimate.
* the altitude relative to where the board was switched on, which does
  not depend on SEA_LEVEL_HPA. Carry the board up a staircase and watch
  it change (about 0.1 hPa per meter near sea level).

The BME280 of the STeaMi V1c sits on the internal I2C bus.
Port of the Arduino Altitude example.
"""

from time import sleep_ms

from bme280 import BME280
from bme280.const import FILTER_16, OSRS_X1, OSRS_X16, STANDBY_62_5_MS
from machine import I2C

# Local sea-level pressure in hPa. 1013.25 is the standard atmosphere.
SEA_LEVEL_HPA = 1013.25

# Update the I2C bus number and pins to match your board
i2c = I2C("I2CINT")

try:
    sensor = BME280(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("BME280 not detected - check that this is a STeaMi V1c board.")
    raise SystemExit

# Oversample the pressure and smooth it: altitude is very sensitive to
# pressure noise.
sensor.set_oversampling(temperature=OSRS_X1, pressure=OSRS_X16, humidity=OSRS_X1)
sensor.set_iir_filter(FILTER_16)
sensor.set_continuous(standby=STANDBY_62_5_MS)
sleep_ms(500)

start_altitude = sensor.altitude(SEA_LEVEL_HPA)
print("Altitude meter started.")

while True:
    try:
        pressure = sensor.pressure_hpa()
    except OSError:
        print("BME280 read failed.")
    else:
        altitude = sensor.altitude(SEA_LEVEL_HPA, pressure_hpa=pressure)
        print(
            "P = {:.2f} hPa  |  altitude = {:.1f} m  |  since start = {:.1f} m".format(
                pressure, altitude, altitude - start_altitude
            )
        )

    sleep_ms(1000)
