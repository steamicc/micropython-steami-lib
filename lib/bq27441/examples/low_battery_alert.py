"""Blink the red LED when the battery drops to 20 % and sound the buzzer
when it falls to 5 %.

The state of charge is printed on every check, once per second.

The BQ27441 sits on the STeaMi internal I2C bus and only answers when a
battery is connected. Works on every release (V1a, V1b and V1c).
Port of the Arduino low_battery_alert example.
"""

from time import sleep_ms

from bq27441 import BQ27441
from machine import I2C, Pin
from steami import no_tone, tone

# Tune to the use case: the LED warns early, the buzzer only when the
# board is about to shut down.
LOW_BATTERY_PERCENT = 20
CRITICAL_BATTERY_PERCENT = 5

BEEP_FREQUENCY_HZ = 1500
BEEP_DURATION_MS = 200
CHECK_PERIOD_MS = 1000


def blink_led():
    led.on()
    sleep_ms(500)
    led.off()


def beep_twice():
    for _ in range(2):
        # tone() does not block: wait for the beep and a short pause.
        tone(BEEP_FREQUENCY_HZ, BEEP_DURATION_MS)
        sleep_ms(BEEP_DURATION_MS + 100)


led = Pin("LED_RED", Pin.OUT)
led.off()

i2c = I2C("I2CINT")

try:
    fuel_gauge = BQ27441(i2c)
except OSError:
    fuel_gauge = None

if fuel_gauge is None:
    print("BQ27441 not detected - check wiring.")
    raise SystemExit

try:
    while True:
        try:
            state_of_charge = fuel_gauge.state_of_charge()
        except OSError:
            # The gauge stops answering when the battery is removed: try
            # again at the next check.
            print("BQ27441 read failed.")
            sleep_ms(CHECK_PERIOD_MS)
            continue

        if state_of_charge <= CRITICAL_BATTERY_PERCENT:
            print("State of charge: {} % - CRITICAL".format(state_of_charge))
            blink_led()
            beep_twice()
        elif state_of_charge <= LOW_BATTERY_PERCENT:
            print("State of charge: {} % - low".format(state_of_charge))
            blink_led()
        else:
            print("State of charge: {} %".format(state_of_charge))

        sleep_ms(CHECK_PERIOD_MS)

except KeyboardInterrupt:
    pass
finally:
    no_tone()
    led.off()
