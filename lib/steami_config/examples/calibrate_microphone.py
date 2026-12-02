"""Calibrate the dB SPL level of the IMP34DT05 microphone against a sound level meter.

The level of Microphone.read() is estimated from the datasheet sensitivity
and can be a few dB off. This example measures a steady sound for 5 s,
compares the average with the level shown by a reference sound level meter
held next to the board, and stores the difference in the persistent config
zone, under the "mi" key that both the MicroPython and the Arduino libraries
read. The board applies it to every Microphone (and to Steami.imp34dt05())
from then on.

Same steps and messages as the Arduino example of the same name.

With a phone sound level meter (often in dB(A)), play from a speaker a noise
filtered to one third of an octave around 1 kHz: the A weighting changes it
by less than 1 dB. Avoid a pure tone: room reflections change its level by
several dB a few centimetres away (a 1 kHz tone gave an offset 9 dB off). A
wide band noise (pink noise) is right only on an unweighted (Z) meter. Make
the sound at least 15 dB louder than the room, and hold the phone right
next to the microphone of the board. An online noise generator can make
this noise, or ffmpeg:

    f="bandpass=f=1000:width_type=o:w=0.33"
    ffmpeg -f lavfi -i "anoisesrc=color=white:duration=60" -af "$f,$f" noise_1khz.wav

Read the level on the reference meter, write it in REFERENCE_DB_SPL below,
then run the example without changing the sound.

Note: this example assumes the drivers are frozen into the firmware.
Use ``make micropython-firmware && make micropython-deploy`` to build a
firmware with the latest drivers before running this script.
"""

import math
from time import sleep_ms

from steami import Microphone, Steami
from steami_config import SteamiConfigSaveError

# The level shown by the reference sound level meter, in dB SPL: edit it.
REFERENCE_DB_SPL = 70.0

WINDOW_MS = 200  # one level every 200 ms, as a sound level meter
MEASURE_MS = 5000  # average over 5 s


def open_config(config):
    """Reload the config zone; True when it can be used, False after printing why not.

    Steami.config() read the zone at startup; the example reads it again
    itself. A failed read looks like an empty zone, which save() would then
    write over the other settings: an empty zone is read again before it is
    trusted, refused when the board found settings in it at startup, and a
    zone that does not hold valid JSON is refused (load() would give an
    empty config).
    """
    found_at_startup = not config.is_empty()
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
        try:
            config.load_strict()
        except ValueError:
            print("The config zone does not hold valid JSON: nothing changed.")
            return False
        if not config.is_empty():
            return True
    if found_at_startup:
        print(
            "The config zone reads empty, but the board read it at startup: "
            "nothing changed, reset the board and try again."
        )
        return False
    print("The config zone is empty: a new one is written.")
    return True


def save_config(config):
    """Save config; True once saved, False after printing why it failed.

    save() erases the config zone, then writes it: when the write fails
    after the erase, the zone is left empty or partial, and the settings it
    held are lost unless they are saved again. They are still in memory, so
    save again before giving up.
    """
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
            print("Saving again...")
        try:
            config.save()
            return True
        except SteamiConfigSaveError as err:
            print("\nSave failed: {}.".format(err))
            if not err.zone_may_be_empty:
                print("The config zone was not changed: nothing saved.")
                return False
    print(
        "The config zone may now be empty: the settings it held (board name, "
        "revision, calibrations) are lost and must be saved again. Run this "
        "example again; if it reports that the zone does not hold valid "
        "JSON, erase the zone first with the erase_config example."
    )
    return False


def average_level(mic):
    """The average of read() over MEASURE_MS, one level per window; nan when none came."""
    total = 0.0
    count = 0
    for _ in range(MEASURE_MS // WINDOW_MS):
        sleep_ms(WINDOW_MS)
        db = mic.read()
        if not math.isnan(db):
            total += db
            count += 1
    return total / count if count else float("nan")


Steami.begin()  # reads the config zone; the microphone is on every release
config = Steami.config()
if config is None:
    print("No config zone: update the DAPLink firmware of the board.")
    raise SystemExit
if not open_config(config):
    raise SystemExit

mic = Microphone()
mic.set_window(WINDOW_MS)
if not mic.begin():
    print("No microphone: {}".format(mic.error()))
    raise SystemExit
# begin() applied the offset stored by an earlier run: measure without it.
driver = Steami.imp34dt05()
if driver is None:
    print("The microphone stopped.")
    raise SystemExit
config.clear_microphone_calibration()
driver.set_level_offset(0.0)

print(
    "Reference: {:.1f} dB SPL. Measuring for 5 s, keep the sound steady...".format(
        REFERENCE_DB_SPL
    )
)
before = average_level(mic)
if math.isnan(before):
    print("No level measured: nothing saved.")
    raise SystemExit
offset = REFERENCE_DB_SPL - before
print("  before: {:.1f} dB SPL -> offset {:+.1f} dB".format(before, offset))

config.set_microphone_calibration(offset)
if not save_config(config):
    raise SystemExit
print("\nCalibration saved.")

# Verify: read the config zone back and apply it.
config.load()
if not config.apply_microphone_calibration(driver):
    print("The config zone read back holds no microphone calibration.")
    raise SystemExit
print("\nVerification (after reload), measuring for 5 s...")
after = average_level(mic)
if math.isnan(after):
    print("  after: no level measured")
else:
    print("  after: {:.1f} dB SPL".format(after))
