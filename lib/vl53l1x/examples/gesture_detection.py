"""Wave a hand quickly in front of the sensor to toggle the blue LED.

A wave is a hand that comes closer than NEAR_MM, then moves away beyond
FAR_MM within WAVE_MAX_MS. A hand that stays in front of the sensor does
nothing.

The VL53L1X sits on the internal I2C bus of every STeaMi release.
Port of the Arduino GestureDetection example.
"""

from time import sleep_ms, ticks_diff, ticks_ms

from machine import I2C, Pin
from vl53l1x import VL53L1X

NEAR_MM = 150
FAR_MM = 250  # larger than NEAR_MM: ignores jitter around the threshold
WAVE_MAX_MS = 600
NEAR_READINGS = 2  # consecutive near readings: ignores a single spurious one

led = Pin("LED_BLUE", Pin.OUT)
led.off()

# The board's internal I2C bus
i2c = I2C("I2CINT")

try:
    sensor = VL53L1X(i2c)
except OSError:
    sensor = None

if sensor is None:
    print("VL53L1X not detected. Check the internal I2C bus.")
    raise SystemExit

sensor.start_ranging()
print("VL53L1X gesture example: wave a hand to toggle the LED")

led_on = False
hand_near = False
hand_arrived_ms = 0
near_count = 0

try:
    while True:
        if not sensor.data_ready():
            sleep_ms(10)
            continue

        distance = sensor.distance_mm()
        near = 0 < distance < NEAR_MM
        far = distance == 0 or distance > FAR_MM  # 0: nothing in range

        if not near:
            near_count = 0
        elif near_count < NEAR_READINGS:
            if near_count == 0:
                hand_arrived_ms = ticks_ms()  # the wave starts with the first near reading
            near_count += 1

        if not hand_near and near_count >= NEAR_READINGS:
            hand_near = True
        elif hand_near and far:
            hand_near = False
            if ticks_diff(ticks_ms(), hand_arrived_ms) <= WAVE_MAX_MS:
                led_on = not led_on
                led.value(led_on)
                print("Wave: LED on" if led_on else "Wave: LED off")

except KeyboardInterrupt:
    pass

finally:
    led.off()
