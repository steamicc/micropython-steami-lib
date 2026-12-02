"""Print the sound level of the IMP34DT05 microphone five times per second.

The level is measured over a 200 ms window; each completed window prints
its estimated dB SPL (uncalibrated, see set_level_offset() in the README).
"""

import time

from im34dt05 import IMP34DT05

mic = IMP34DT05()
if not mic.begin():
    print("Microphone not detected")
    raise SystemExit
mic.set_level_window_ms(200)

try:
    while True:
        if mic.level_ready():
            print("{:.1f} dB SPL".format(mic.level_db_spl()))
        time.sleep_ms(10)
finally:
    mic.end()
