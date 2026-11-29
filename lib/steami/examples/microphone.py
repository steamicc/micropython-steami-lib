"""Sound meter: print the sound level each time a 200 ms window completes.

Works on every release: the IMP34DT05 microphone is on V1a, V1b and V1c.
read() gives an estimate in dB SPL, from about 30 (a quiet room) to 100 at
the default volume. It is not A-weighted: a low rumble reads louder than on
a sound meter in dB(A).

The microphone takes about 6600 bytes of RAM: in a program that also uses
the Screen, create and begin() the Screen first.

If the microphone sends no sound, begin() returns False and error() says why;
the library also prints one message with its code.
"""

from time import sleep_ms

from steami import Microphone

mic = Microphone()

if mic.begin():
    print("Microphone:", mic.chip())
else:
    print("No microphone:", mic.error())

mic.set_window(200)

while True:
    if mic.level_ready():
        print("{:.1f} dB SPL (peak {})".format(mic.read(), mic.peak()))
    sleep_ms(10)
