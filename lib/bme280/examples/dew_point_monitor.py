"""Compute the dew point from temperature and humidity, and warn when
condensation risk is high (T - Td < 2 C).

dew_point() uses the Magnus formula. It takes its own measurement, a few
milliseconds after read(): the driver has no helper that computes the dew
point from values already read (Arduino dewPointFrom()).

The BME280 of the STeaMi V1c sits on the internal I2C bus.
Port of the Arduino DewPointMonitor example.
"""

from time import sleep_ms

from bme280 import BME280
from machine import I2C

# Warn when the air is less than this far above its dew point
CONDENSATION_MARGIN_C = 2.0

# Update the I2C bus number and pins to match your board
i2c = I2C(1)

try:
    sensor = BME280(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("BME280 not detected - check that this is a STeaMi V1c board.")
    raise SystemExit

print("Dew point monitor started.")

while True:
    try:
        temperature, _, humidity = sensor.read()
        dew_point = sensor.dew_point()
    except OSError:
        print("BME280 read failed.")
    else:
        print(
            "T = {:.2f} C  |  H = {:.1f} %  |  Td = {:.2f} C".format(
                temperature, humidity, dew_point
            )
        )

        if (temperature - dew_point) < CONDENSATION_MARGIN_C:
            print("Condensation risk is high.")

    sleep_ms(1000)
