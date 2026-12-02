"""Show the dominant frequency of the sound and its note.

dominant_frequency_hz() records 32 ms of sound (512 samples) and finds its
strongest frequency with an FFT. The script converts it into the nearest
note of the equal-tempered scale (A4 = 440 Hz) and the gap in cents
(100 cents = one semitone): a small tuner. Whistle, sing a note, or play
one with a phone app near the board.

Quiet sounds are skipped: below SILENCE_DBFS the strongest frequency is
just noise.

Testing it with the board's own buzzer (steami.tone(f)): stay between
2000 and 4000 Hz. The piezo buzzer resonates near 3 kHz, so for a lower
tone one of its harmonics is louder than the tone itself and the meter
shows that harmonic (1000 Hz reads about 3000 Hz). A real instrument,
a voice or a phone app does not have this problem.

Port of the Arduino FrequencyMeter example.
"""

import math
from time import sleep_ms

from im34dt05 import IMP34DT05

SILENCE_DBFS = -50.0
A4_HZ = 440.0
PERIOD_MS = 250

NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def round_half_away(x):
    # As C lroundf(): halves go away from zero (round() goes to even).
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def note_text(frequency):
    """'A4 +0 cents': the nearest note and the gap to it."""
    # MIDI note number: 69 is A4, one unit per semitone.
    midi = 69.0 + 12.0 * math.log(frequency / A4_HZ) / math.log(2)
    nearest = round_half_away(midi)
    cents = round_half_away((midi - nearest) * 100.0)
    octave = nearest // 12 - 1
    return "{}{} {:+d} cents".format(NOTE_NAMES[nearest % 12], octave, cents)


mic = IMP34DT05()
if not mic.begin():
    print("Microphone not detected - check that this is a STeaMi board.")
    raise SystemExit
mic.set_level_window_ms(50)

print("Make a sound: whistle, sing or play a note.")

try:
    while True:
        frequency = mic.dominant_frequency_hz()
        dbfs = mic.level_dbfs()  # level of the last 50 ms

        if math.isnan(frequency) or math.isnan(dbfs) or dbfs < SILENCE_DBFS:
            print("(too quiet)")
        else:
            print("{:.1f} Hz  {}  ({:.0f} dBFS)".format(frequency, note_text(frequency), dbfs))

        sleep_ms(PERIOD_MS)
except KeyboardInterrupt:
    pass
finally:
    mic.end()
