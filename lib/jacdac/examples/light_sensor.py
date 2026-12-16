# Print the light level of the Jacdac Light Sensor twice a second.
from time import sleep_ms

from jacdac import LightSensor

sensor = LightSensor()

while True:
    print("Light:", sensor.light_level(), "%")
    sleep_ms(500)
