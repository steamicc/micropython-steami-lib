# Print the distance seen by the Jacdac Sonar Sensor twice a second.
from time import sleep_ms

from jacdac import SonarSensor

sensor = SonarSensor()

while True:
    print("Distance:", sensor.distance(), "cm")
    sleep_ms(500)
