"""Light the green LED while someone speaks.

The script reads the microphone samples (IMP34DT05, 16 kHz) in 20 ms
frames and tells voice from silence with three simple rules:

  - loud enough: the frame is MARGIN_DB above the background noise,
    whose level the script follows (and above MIN_VOICE_DBFS);
  - voice-like: few zero crossings. Voiced sounds (vowels) carry most of
    their energy below 1 kHz, while hiss and rustle cross zero far more
    often;
  - long enough: ATTACK_FRAMES voice frames in a row (80 ms), so that a
    clap or a knock does not count.

The LED stays on HANGOVER_MS after the last voice frame, to ride over
the short pauses between words.

The console shows each start and end of speech, and twice per second
the level, the background noise and the zero crossing rate: use them to
tune the constants for the room.

Port of the Arduino VoiceActivityDetector example.
"""

from array import array
from time import ticks_diff, ticks_ms

from im34dt05 import IMP34DT05, compute_rms, rms_to_dbfs
from machine import Pin

FRAME_SAMPLES = 320  # 20 ms at 16 kHz
MARGIN_DB = 10.0  # frame level above the background
MIN_VOICE_DBFS = -55.0  # quieter frames are never voice
MAX_CROSSING_RATE = 0.25  # zero crossings per sample
ATTACK_FRAMES = 4  # 80 ms of voice before the LED lights
HANGOVER_MS = 400  # LED kept on through short pauses
REPORT_FRAMES = 25  # one status line every 500 ms

# The background level goes down fast when the room gets quieter, up
# slowly when it gets louder, and even more slowly during voice frames, so
# that a long speech is not taken for background noise, while a steady new
# noise (a fan) still ends up in the background.
FLOOR_DOWN = 0.2
FLOOR_UP = 0.01  # about 2 s
FLOOR_UP_VOICE = 0.001  # about 20 s


def zero_crossing_rate(samples):
    """Share of consecutive samples whose sign differs (a sine at f Hz
    gives 2 * f / 16000)."""
    crossings = 0
    previous = samples[0] < 0
    for sample in samples:
        negative = sample < 0
        if negative != previous:
            crossings += 1
        previous = negative
    return crossings / (len(samples) - 1)


led = Pin("LED_GREEN", Pin.OUT)
led.off()

mic = IMP34DT05()
if not mic.begin():
    print("Microphone not detected - check that this is a STeaMi board.")
    raise SystemExit

print("Speak near the board.")

frame = array("h", [0] * FRAME_SAMPLES)
view = memoryview(frame)
filled = 0

background = None  # dBFS, None until the first frame
voice_run = 0  # voice frames in a row
speaking = False
speech_start_ms = 0
last_voice_ms = 0
frames_since_report = 0

try:
    while True:
        # The driver keeps 64 ms of samples: read them often enough.
        # block=True waits for the rest of the frame (at most 20 ms).
        filled += mic.readinto(view[filled:], True)
        if filled < FRAME_SAMPLES:
            continue
        filled = 0

        dbfs = rms_to_dbfs(compute_rms(frame))
        crossing_rate = zero_crossing_rate(frame)
        now = ticks_ms()

        if background is None:
            background = dbfs  # first frame

        loud = dbfs >= background + MARGIN_DB and dbfs >= MIN_VOICE_DBFS
        voiced = crossing_rate <= MAX_CROSSING_RATE
        voice_frame = loud and voiced

        # Follow the background noise.
        if dbfs < background:
            background += FLOOR_DOWN * (dbfs - background)
        else:
            background += (FLOOR_UP_VOICE if voice_frame else FLOOR_UP) * (dbfs - background)

        if voice_frame:
            voice_run = min(voice_run + 1, ATTACK_FRAMES)
            if voice_run >= ATTACK_FRAMES:
                last_voice_ms = now
                if not speaking:
                    speaking = True
                    speech_start_ms = now
                    led.on()
                    print("Voice")
        else:
            voice_run = 0

        if speaking and ticks_diff(now, last_voice_ms) >= HANGOVER_MS:
            speaking = False
            led.off()
            print("Silence (spoke for {} ms)".format(ticks_diff(last_voice_ms, speech_start_ms)))

        frames_since_report += 1
        if frames_since_report >= REPORT_FRAMES:
            frames_since_report = 0
            print(
                "  level {:.1f} dBFS  background {:.1f} dBFS  zero crossings {:.2f}".format(
                    dbfs, background, crossing_rate
                )
            )
except KeyboardInterrupt:
    pass
finally:
    led.off()
    mic.end()
