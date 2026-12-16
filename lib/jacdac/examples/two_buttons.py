# Two Jacdac Keycap Buttons: the student shows which is left and which is right.
from time import sleep_ms

from jacdac import KeycapButton

left = KeycapButton.choose("Press the left button")
right = KeycapButton.choose("Press the right button")

while True:
    if left.was_pressed():
        print("left")
    if right.was_pressed():
        print("right")
    sleep_ms(20)
