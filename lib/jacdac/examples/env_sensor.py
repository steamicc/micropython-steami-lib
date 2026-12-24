# Print the temperature and the humidity of the Jacdac Env Sensor every 2 seconds.
from time import sleep_ms

from jacdac import EnvSensor

sensor = EnvSensor()

while True:
    print("Temperature:", sensor.temperature(), "C, humidity:", sensor.humidity(), "%")
    sleep_ms(2000)
