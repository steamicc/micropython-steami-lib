"""Log the sound level to a CSV file on the STeaMi USB drive.

WARNING: this script writes to the external flash of the DAPLink chip (the
user file of the STeaMi USB drive), and erases that file when button A is
held at start-up.

The microphone (IMP34DT05) measures the sound over 1 s windows. Every
LOG_PERIOD_S seconds, the script appends one line to the user file that
the DAPLink chip keeps in its external flash:

    seconds,leq_db_spl,max_db_spl,peak

  - seconds: time since the script started,
  - leq_db_spl: average level of the period, as a sound level meter
    computes it (the mean of the sound energy, not of the dB values),
  - max_db_spl: level of the loudest 1 s window of the period,
  - peak: largest sample of the period, in PCM units (32767 = clipping).

The dB SPL values are estimated from the datasheet sensitivity, not
calibrated: compare with a sound level meter and use set_level_offset()
(see the README).

The DAPLink chip keeps a single user file, shared with the other logging
scripts: the script names it SOUND.CSV if it has no name yet, and never
erases it on its own. Hold button A while the script starts to erase it.
The blue LED lights up while a line is written. Unplug and replug the
board to see the lines in the file of the STeaMi USB drive, then open it
in a spreadsheet to draw the curve. Each line is also printed.

Port of the Arduino SoundLogger example.
"""

import math
from time import sleep_ms, ticks_diff, ticks_ms

from daplink_bridge import DaplinkBridge
from daplink_bridge.const import DAPLINK_BRIDGE_WHO_AM_I_VAL
from daplink_flash import DaplinkFlash
from im34dt05 import IMP34DT05, rms_to_dbfs
from machine import I2C, Pin

WINDOW_MS = 1000  # one level per second
LOG_PERIOD_S = 10  # one CSV line every 10 windows

HEADER = "seconds,leq_db_spl,max_db_spl,peak"


def halt(message):
    """Print a message and stop: the logger cannot work without the flash
    or the microphone."""
    print(message)
    raise SystemExit


def to_db_spl(rms, ref_dbfs, ref_db_spl):
    # The dB SPL estimate is the dBFS value shifted by a constant that
    # depends on the volume and on set_level_offset(): take it from a
    # measured window.
    return rms_to_dbfs(rms) + (ref_db_spl - ref_dbfs)


start_ms = ticks_ms()

led = Pin("LED_BLUE", Pin.OUT)
led.off()
button_a = Pin("A_BUTTON", Pin.IN, Pin.PULL_UP)

bridge = DaplinkBridge(I2C("I2CINT"))  # the board's internal I2C bus
flash = DaplinkFlash(bridge)

try:
    bridge_found = bridge.device_id() == DAPLINK_BRIDGE_WHO_AM_I_VAL
except OSError:
    bridge_found = False
if not bridge_found:
    halt("DAPLink bridge not found.")

# A file that was never named has an erased name zone: its 0xFF bytes are
# not text, so get_filename() raises UnicodeError (a ValueError).
try:
    name, ext = flash.get_filename()
except ValueError:
    try:
        flash.set_filename("SOUND", "CSV")
        name, ext = flash.get_filename()
    except (OSError, ValueError):
        halt("Could not name the file.")
print("File: {}.{}".format(name, ext))

if button_a.value() == 0:
    print("Button A held: erasing the file...")
    # clear_flash() does not wait for the end of the erase: read_sector()
    # waits for it, and an erased file reads 0xFF.
    try:
        flash.clear_flash()
        flash.read_sector(0)
    except OSError:
        halt("Could not erase the file.")

# A new or erased file starts with the CSV header. The file ends at its
# first 0xFF byte: when the very first byte is 0xFF, the file is empty.
try:
    file_empty = flash.read_sector(0)[0] == 0xFF
except OSError:
    file_empty = True
if file_empty:
    try:
        flash.write_line(HEADER)
    except OSError:
        print("Write failed (flash full?).")

mic = IMP34DT05()
if not mic.begin():
    halt("Microphone not detected - check that this is a STeaMi board.")
mic.set_level_window_ms(WINDOW_MS)

print("Logging the sound level every {} s.".format(LOG_PERIOD_S))

# Accumulated over the current period.
sum_mean_square = 0.0  # sum of the squared RMS of the windows
max_rms = 0.0
max_peak = 0
windows = 0

try:
    while True:
        if not mic.level_ready():
            sleep_ms(10)  # the current 1 s window is not finished yet
            continue

        rms, peak, dbfs, db_spl = mic.level()
        if math.isnan(rms):
            continue
        sum_mean_square += rms * rms
        max_rms = max(max_rms, rms)
        max_peak = max(max_peak, peak)
        windows += 1
        if windows < LOG_PERIOD_S:
            continue

        leq = to_db_spl(math.sqrt(sum_mean_square / windows), dbfs, db_spl)
        loudest = to_db_spl(max_rms, dbfs, db_spl)
        line = "{},{:.1f},{:.1f},{}".format(
            ticks_diff(ticks_ms(), start_ms) // 1000, leq, loudest, max_peak
        )
        sum_mean_square = 0.0
        max_rms = 0.0
        max_peak = 0
        windows = 0

        # About 6 ms per byte; the microphone keeps measuring meanwhile.
        led.on()
        try:
            flash.write_line(line)
        except OSError:
            print("Write failed (flash full?).")
        else:
            print(line)
        finally:
            led.off()
except KeyboardInterrupt:
    pass
finally:
    led.off()
    mic.end()
