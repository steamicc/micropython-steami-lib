"""Data logger: append a CSV line to the user file every 10 seconds.

The DAPLink chip keeps one user file in its 8 MB external flash. At
start-up the script prints the file, names it LOG.CSV if it has no name
yet, then appends "seconds,light" lines. Unplug the USB
cable and the battery, then plug the board back in, to see the new content in
the LOG.CSV file of the STeaMi USB drive.

Each line holds the seconds since the script started and the voltage of
pin P3 (A0 on Arduino), scaled from 0 to 1023 like analogRead() with its
default 10-bit resolution.

The file is never erased here. To start over, call flash.clear_flash().
"""

from time import sleep_ms, ticks_diff, ticks_ms

from daplink_bridge import DaplinkBridge
from daplink_bridge.const import DAPLINK_BRIDGE_WHO_AM_I_VAL
from daplink_flash import DaplinkFlash
from machine import ADC, I2C, Pin

PERIOD_MS = 10000
PREVIEW_BYTES = 1024

start_ms = ticks_ms()

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)
adc = ADC(Pin("P3"))

try:
    found = bridge.device_id() == DAPLINK_BRIDGE_WHO_AM_I_VAL
except OSError:
    found = False
if not found:
    print("DAPLink bridge not found.")
    raise SystemExit

# A file that was never named has an erased name zone: its 0xFF bytes are
# not text, so get_filename() raises UnicodeError (a ValueError).
try:
    name, ext = flash.get_filename()
    named = True
except ValueError:
    named = False

if named:
    print("File: {}.{}".format(name, ext))
else:
    try:
        flash.set_filename("LOG", "CSV")
        named = True
    except OSError:
        print("Could not name the file.")
if not named:
    raise SystemExit

# read(length) returns the raw bytes: the file ends at the first 0xFF.
content = flash.read(PREVIEW_BYTES).split(b"\xff")[0]
print("Current content (first {} bytes):".format(len(content)))
print(content.decode())

if len(content) == 0:
    flash.write_line("seconds,light")

try:
    while True:
        seconds = ticks_diff(ticks_ms(), start_ms) // 1000
        line = "{},{}".format(seconds, adc.read_u16() >> 6)
        try:
            flash.write_line(line)
        except OSError:
            print("Write failed (flash full?).")
        else:
            print("Logged: " + line)
        sleep_ms(PERIOD_MS)
except KeyboardInterrupt:
    pass
