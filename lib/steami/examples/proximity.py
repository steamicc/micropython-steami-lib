"""Print the proximity measured by the APDS-9960 twice per second.

V1a and V1b only. A V1c has no proximity sensor: begin() returns False and the
library prints one message ending in (E20).

read() is the raw proximity count of the sensor, from 0 to 255, higher as an
object comes closer (not a distance: a light object reads higher than a dark
one at the same place). Move a hand over the sensor, a few centimetres away.
"""

from time import sleep_ms

from steami import Proximity

proximity = Proximity()

proximity.begin()
if proximity.is_available():
    print("Proximity sensor:", proximity.chip())
else:
    print("No proximity sensor:", proximity.error())
    raise SystemExit

while True:
    print("proximity", proximity.read())
    sleep_ms(500)
