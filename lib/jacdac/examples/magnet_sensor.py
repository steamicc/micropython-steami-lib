# Say when a magnet comes near the Jacdac Magnet Sensor, and print its strength.
from time import sleep_ms

from jacdac import MagnetSensor

sensor = MagnetSensor()

while True:
    if sensor.was_detected():
        print("Magnet!")
    print("Strength:", sensor.strength(), "%")
    sleep_ms(500)
