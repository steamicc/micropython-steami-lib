"""Show the battery charge on the screen, as mockup 02 of the tutorials.

A title, the charge in percent, a bar filled in green, and the voltage in
millivolts above the name of the fuel gauge, once per second: the same screen
as the Arduino ScreenBattery example.

Runs on every release: V1a/V1b have a 128 px screen with 16 grey levels, V1c a
240 px colour screen; all of them read the BQ27441 gauge. The screen lays
itself out for the panel it finds.

If the gauge does not answer (for example with no battery plugged in), the
screen shows "0", an empty bar and "--" in place of the voltage; the library
prints one message with its code.
"""

import math
from time import sleep_ms

from steami import Battery, Screen
from steami_screen import GREEN

# --- Screen setup ---
screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

# --- Gauge setup ---
battery = Battery()
battery.begin()

# --- Main loop ---
try:
    while True:
        volts = battery.voltage()  # nan when the gauge does not answer
        text = "--" if math.isnan(volts) else "{} mV".format(round(volts * 1000))
        percent = battery.percent()

        screen.clear()
        screen.title("Battery")
        # y_offset -12 (128 px units) for both, as the tutorial:
        # value, bar and two subtitle lines fit together.
        screen.value(percent, unit="%", y_offset=-12)
        screen.bar(percent, max_val=100, y_offset=-12, color=GREEN)
        screen.subtitle(text, "BQ27441")
        screen.show()

        sleep_ms(1000)
except KeyboardInterrupt:
    pass
finally:
    screen.clear()
    screen.show()
