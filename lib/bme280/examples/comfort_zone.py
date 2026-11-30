"""Classify the room as comfortable / too dry / too humid / too cold / too hot.

Thresholds picked for indoor comfort in temperate climates:

* T  in [18 C, 26 C]
* RH in [30 %, 65 %]

Anything outside these bounds is flagged with a textual label. The dew
point is printed too: above about 16 C the air feels muggy.

dew_point() takes its own measurement, a few milliseconds after read():
the driver has no helper that computes the dew point from values already
read (Arduino dewPointFrom()).

The BME280 of the STeaMi V1c sits on the internal I2C bus.
Port of the Arduino ComfortZone example.
"""

from time import sleep_ms

from bme280 import BME280
from machine import I2C

# Indoor comfort bounds (temperate climates)
TEMPERATURE_MIN_C = 18.0
TEMPERATURE_MAX_C = 26.0
HUMIDITY_MIN_RH = 30.0
HUMIDITY_MAX_RH = 65.0


def classify_comfort(temperature, humidity):
    if temperature < TEMPERATURE_MIN_C:
        return "Too cold"
    if temperature > TEMPERATURE_MAX_C:
        return "Too hot"
    if humidity < HUMIDITY_MIN_RH:
        return "Too dry"
    if humidity > HUMIDITY_MAX_RH:
        return "Too humid"
    return "Comfortable"


# Update the I2C bus number and pins to match your board
i2c = I2C(1)

try:
    sensor = BME280(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("BME280 not detected - check that this is a STeaMi V1c board.")
    raise SystemExit

print("Comfort zone monitor started.")

while True:
    try:
        temperature, _, humidity = sensor.read()
        dew_point = sensor.dew_point()
    except OSError:
        print("BME280 read failed.")
    else:
        print(
            "T = {:.2f} C  |  H = {:.1f} %  |  Td = {:.1f} C  ->  {}".format(
                temperature,
                humidity,
                dew_point,
                classify_comfort(temperature, humidity),
            )
        )

    sleep_ms(1000)
