# Print the moisture of the soil seen by the Jacdac Moisture Sensor twice a second.
from time import sleep_ms

from jacdac import MoistureSensor

sensor = MoistureSensor()

while True:
    print("Moisture:", sensor.moisture(), "%")
    sleep_ms(500)
