# Print the pH of the liquid seen by the Jacdac pH Sensor twice a second.
from time import sleep_ms

from jacdac import PhSensor

sensor = PhSensor()

while True:
    print("pH:", sensor.ph())
    sleep_ms(500)
