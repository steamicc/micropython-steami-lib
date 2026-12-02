"""Toggle the blue LED each time you clap your hands.

The driver measures the sound over short 10 ms windows. A clap is a
sharp peak: much louder than the background noise (whose level the
script follows slowly) and above an absolute threshold. After a clap,
the script ignores the sound for 300 ms so that the echo of the same
clap does not count twice.

Tune PEAK_MIN and PEAK_RATIO if the room is noisy or the claps too far.
Port of the Arduino ClapDetector example.
"""

from time import sleep_ms, ticks_diff, ticks_ms

from im34dt05 import IMP34DT05
from machine import Pin

WINDOW_MS = 10
PEAK_MIN = 8000  # absolute threshold, PCM units (max 32768)
PEAK_RATIO = 8.0  # peak / background RMS
HOLD_OFF_MS = 300  # ignore the echo of a clap
BACKGROUND_SMOOTHING = 0.02

led = Pin("LED_BLUE", Pin.OUT)
led.off()

mic = IMP34DT05()
if not mic.begin():
    print("Microphone not detected - check that this is a STeaMi board.")
    raise SystemExit
mic.set_level_window_ms(WINDOW_MS)

print("Clap your hands near the board.")

background = 0.0  # slow average of the RMS, between claps
last_clap_ms = 0
claps = 0
led_on = False

try:
    while True:
        if not mic.level_ready():
            sleep_ms(1)  # a window lasts 10 ms: poll well within it
            continue
        rms, peak, _, _ = mic.level()
        now = ticks_ms()

        if claps and ticks_diff(now, last_clap_ms) < HOLD_OFF_MS:
            continue  # still in the echo of the last clap

        loud = peak >= PEAK_MIN
        sharp = peak >= PEAK_RATIO * background
        if loud and sharp:
            last_clap_ms = now
            claps += 1
            led_on = not led_on
            led.value(led_on)
            print("Clap #{}  peak {}  background RMS {:.0f}".format(claps, peak, background))
            continue

        # Follow the background noise slowly (first window: take it as is).
        if background == 0.0:
            background = rms
        else:
            background += BACKGROUND_SMOOTHING * (rms - background)
except KeyboardInterrupt:
    pass
finally:
    led.off()
    mic.end()
