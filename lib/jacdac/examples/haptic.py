# Make the Jacdac Haptic Output vibrate, stronger and stronger.
from time import sleep_ms

from jacdac import Haptic

haptic = Haptic()

for percent in (40, 60, 80, 100):
    print("Vibration:", percent, "%")
    haptic.vibrate(400, percent)
    sleep_ms(1000)
