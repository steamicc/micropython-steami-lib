"""Print each hand gesture seen by the APDS-9960.

V1a and V1b only. A V1c has no gesture sensor: begin() returns False and the
library prints one message ending in (E20).

Sweep a hand above the sensor: LEFT, RIGHT, UP or DOWN. Nothing is printed
while there is no gesture. NEAR and FAR need about twelve steady batches, 30 ms
apart: more than read(200) reads, so they do not show here. begin() turns the gesture engine on, and
while it tracks a hand the light and colour readings freeze.
"""

from time import sleep

from steami import Gesture

gesture = Gesture()

if gesture.begin():
    print("Gesture sensor:", gesture.chip())
    while True:
        direction = gesture.read(200)
        if direction != Gesture.NONE:
            print(Gesture.name(direction))
        # read() returns at once when no gesture is pending: do not spin on the bus.
        sleep(0.01)
else:
    print("No gesture sensor:", gesture.error())
