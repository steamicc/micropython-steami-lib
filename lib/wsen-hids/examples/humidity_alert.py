"""Sound the on-board buzzer when ambient humidity climbs past a mold-risk
threshold (70 %RH).

The sensor runs in continuous mode at 1 Hz. Above the threshold, a warning
is printed and the buzzer beeps twice. steami.tone() stops each beep by
itself, without blocking.

The WSEN-HIDS of the STeaMi V1a/V1b sits on the internal I2C bus (the V1c
has a BME280 instead).
Port of the Arduino HumidityAlert example.
"""

from time import sleep_ms

from machine import I2C
from steami import no_tone, tone
from wsen_hids import WSEN_HIDS

HUMIDITY_THRESHOLD = 70.0  # %RH - mold risk above this


def buzz_alert():
    tone(1500, 200)
    sleep_ms(300)
    tone(1500, 200)


# Update the I2C bus number and pins to match your board
i2c = I2C("I2CINT")

try:
    sensor = WSEN_HIDS(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("WSEN-HIDS not detected - check wiring and I2C address.")
    raise SystemExit

sensor.set_continuous(WSEN_HIDS.ODR_1_HZ)
print("Humidity alert started.")

try:
    while True:
        if not sensor.data_ready():
            sleep_ms(10)
            continue

        humidity, temperature = sensor.read()

        print("T = {:.2f} C  |  H = {:.1f} %".format(temperature, humidity))

        if humidity > HUMIDITY_THRESHOLD:
            print("Warning: humidity too high (mold risk).")
            buzz_alert()

        # Wait for the next 1 Hz sample. The 10 ms poll above only kicks in
        # for the last fraction of a second before the next data-ready flag.
        sleep_ms(1000)

except KeyboardInterrupt:
    pass
finally:
    no_tone()
    sensor.power_off()
