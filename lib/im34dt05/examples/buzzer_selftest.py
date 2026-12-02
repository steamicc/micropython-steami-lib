"""The board listens to its own buzzer.

The script plays a series of tones on the STeaMi buzzer with tone(), and
for each one measures the dominant frequency heard by the microphone.
A tone passes when the measured frequency is within 2 % of the played
one (the microphone clock comes from the internal 16 MHz oscillator,
accurate to about 1 %). It is a quick check that both the buzzer and the
microphone work, and a demonstration of how a frequency is measured.

The tones stay between 2000 and 4000 Hz, the useful range of the
buzzer. It is a small piezo that resonates near 3 kHz. tone() drives it
with a square wave (odd harmonics), and the piezo itself adds even ones:
for a low tone, the harmonic that falls near 3 kHz comes out louder than
the tone itself. On a STeaMi V1c, 1000 Hz is heard at 3000 Hz (third
harmonic) and 1500 Hz at 3000 Hz (second harmonic), while 2000, 2500,
3000 and 4000 Hz were heard within 0.1 %. If the measured frequency is a
multiple of the played one, the script says which harmonic it heard.

Run the script again to repeat the test.
Port of the Arduino BuzzerSelfTest example.
"""

import math
from time import sleep_ms

from im34dt05 import IMP34DT05
from steami import no_tone, tone

# The buzzer's useful range (see above): no tone under 2 kHz.
TONES_HZ = (2000, 2500, 3000, 3500, 4000)
TOLERANCE = 0.02  # 2 %
MEASURES = 3  # per tone, the median is kept


def median3(a, b, c):
    if a > b:
        a, b = b, a
    b = min(b, c)
    return a if a > b else b


def test_tone(played):
    tone(played)
    sleep_ms(100)  # let the sound and the filters settle

    measures = [mic.dominant_frequency_hz() for _ in range(MEASURES)]
    dbfs = mic.level_dbfs()
    no_tone()

    heard = median3(*measures)
    passed = not math.isnan(heard) and abs(heard - played) <= TOLERANCE * played

    if passed:
        verdict = "PASS"
    else:
        verdict = "FAIL"
        if not math.isnan(heard):
            ratio = heard / played
            rounded = math.floor(ratio + 0.5)
            if rounded >= 2 and abs(ratio - rounded) <= TOLERANCE * rounded:
                verdict = "FAIL (harmonic x{})".format(rounded)
    print("Played {} Hz, heard {:.1f} Hz ({:.0f} dBFS): {}".format(played, heard, dbfs, verdict))

    sleep_ms(150)  # silence between tones
    return passed


mic = IMP34DT05()
if not mic.begin():
    print("Microphone not detected - check that this is a STeaMi board.")
    raise SystemExit
mic.set_level_window_ms(50)

try:
    sleep_ms(200)
    print("Background level: {:.1f} dBFS".format(mic.level_dbfs()))

    passed = 0
    for played in TONES_HZ:
        if test_tone(played):
            passed += 1

    print(
        "Result: {}/{} tones recognised - SELF-TEST {}".format(
            passed, len(TONES_HZ), "PASSED" if passed == len(TONES_HZ) else "FAILED"
        )
    )
except KeyboardInterrupt:
    pass
finally:
    no_tone()
    mic.end()
