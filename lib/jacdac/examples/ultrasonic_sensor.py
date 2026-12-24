# Print the distance seen by the Jacdac Ultrasonic Sensor twice a second.
from time import sleep_ms

from jacdac import UltrasonicSensor

sensor = UltrasonicSensor()

while True:
    print("Distance:", sensor.distance(), "cm")
    sleep_ms(500)
