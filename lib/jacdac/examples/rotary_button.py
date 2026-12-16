# Print the position of the Jacdac Rotary Button (20 clicks per turn) and its presses.
from time import sleep_ms

from jacdac import RotaryButton

knob = RotaryButton()

while True:
    print("Position:", knob.position(), "clicks, presses:", knob.get_presses())
    sleep_ms(500)
