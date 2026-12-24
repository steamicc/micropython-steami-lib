# Watch the Jacdac Power module: its status, and the overloads.
from time import sleep_ms

from jacdac import PowerModule

power = PowerModule()

while True:
    print("Power module:", power.status())
    if power.was_overloaded():
        print("Overload: unplug a servo or a strip")
    sleep_ms(1000)
