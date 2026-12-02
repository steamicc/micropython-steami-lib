"""Sound level meter on the screen, as the Arduino ScreenSoundLevel example.

A round gauge filled from 30 to 100 dB SPL, a title, the level in large digits
with its unit, and the name of the microphone below, five times per second.

Runs on every release: V1a/V1b have a 128 px screen with 16 grey levels, V1c a
240 px colour screen; all of them have the IMP34DT05 PDM microphone. The
screen lays itself out for the panel it finds.

The level is the estimate of read() over a 200 ms window, not calibrated: a
quiet room reads about 30 to 50 dB, a voice close to the board 70 dB or more.
The gauge turns red above 85 dB.

The microphone takes about 6900 bytes of RAM: the Screen is created and begun
first.

If the microphone sends no sound, read() gives nan: the gauge stays empty and
the screen shows "--"; the library prints one message with its code.
"""

from time import sleep_ms

from steami import Microphone, Screen
from steami_screen import LIGHT, RED

# --- Screen setup ---
screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

# --- Microphone setup ---
microphone = Microphone()
microphone.begin()
microphone.set_window(200)

# --- Main loop ---
try:
    while True:
        db = microphone.read()  # the last 200 ms window, never waits once started

        screen.clear()
        # First: the text paints over the gauge.
        screen.gauge(db, min_val=30, max_val=100, color=RED if db > 85 else LIGHT)
        screen.title("Sound level")
        screen.value(round(db, 1), unit="dB")  # one decimal, as on Arduino; nan shows "--"
        screen.subtitle(microphone.chip())  # "IMP34DT05"
        screen.show()

        sleep_ms(200)
except KeyboardInterrupt:
    pass
finally:
    screen.clear()
    screen.show()
