"""Print a proximity gauge from the VL53L1X twice per second, and "near" under 100 mm.

Works on every release (V1a, V1b and V1c): Proximity reads the time-of-flight
sensor of Distance. read() gives 255 minus the distance in millimetres, from
255 at contact down to 0 at 255 mm and beyond, and 0 when no target is seen.
is_near() is True when a target is closer than 100 mm.

Move a hand towards the front of the board.
"""

from time import sleep_ms

from steami import Proximity

GAUGE_WIDTH = 20

proximity = Proximity()

if proximity.begin():
    print("Proximity sensor:", proximity.chip())
else:
    print("No proximity sensor:", proximity.error())

while True:
    value = proximity.read()
    filled = value * GAUGE_WIDTH // 255
    gauge = "#" * filled + "." * (GAUGE_WIDTH - filled)
    print("[{}] {:3d} {}".format(gauge, value, "near" if proximity.is_near() else ""))
    sleep_ms(500)
