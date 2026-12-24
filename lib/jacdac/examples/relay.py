# Close the contact of the Jacdac Relay for one second out of two, ten times.
from time import sleep_ms

from jacdac import Relay

relay = Relay()

try:
    for _ in range(10):
        relay.on()
        print("Relay on:", relay.is_on())
        sleep_ms(1000)
        relay.off()
        print("Relay on:", relay.is_on())
        sleep_ms(1000)
finally:
    relay.off()
