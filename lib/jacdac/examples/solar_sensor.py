# Print the light level seen by the Jacdac Solar Sensor twice a second.
from time import sleep_ms

from jacdac import SolarSensor

sensor = SolarSensor()

while True:
    print("Light:", sensor.light_level(), "%")
    sleep_ms(500)
