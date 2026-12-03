"""Print the orientation of the board when it changes, and catch a free fall.

Works on every release (V1a, V1b and V1c): the ISM330DL accelerometer.
orientation() tells which face points down ("SCREEN_UP", "TOP_EDGE_DOWN"...,
"MOVING" between two). is_falling() is True while the board falls freely: the
accelerometer then reads close to 0 g. Drop the board a few centimetres onto
a soft cushion to see it.

If the accelerometer does not answer, begin() returns False and error() says
why; the library also prints one message with its code.
"""

from time import sleep_ms

from steami import Accelerometer

accelerometer = Accelerometer()

if accelerometer.begin():
    print("Accelerometer:", accelerometer.chip())
else:
    print("No accelerometer:", accelerometer.error())
    raise SystemExit

last = None
while True:
    if accelerometer.is_falling():
        print("Falling!")
    orientation = accelerometer.orientation()
    if orientation != last:
        print(orientation)
        last = orientation
    sleep_ms(10)
