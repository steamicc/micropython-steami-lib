# Count the presses on the Jacdac Keycap Button, even those made during the sleep.
from time import sleep_ms

from jacdac import KeycapButton

button = KeycapButton()

while True:
    print("Presses this second:", button.get_presses())
    sleep_ms(1000)
