"""Log the battery every minute to a CSV file on the STeaMi USB drive, to
plot how long a charge lasts.

Each line holds the seconds since start-up, the voltage (mV), the state of
charge (%), the average current (mA, negative while the battery
discharges) and the remaining capacity (mAh):

    seconds,voltage_mv,charge_percent,current_ma,remaining_mah
    0,3987,82,-48,512
    60,3984,82,-47,511

Run the board on its battery, USB unplugged, for the time of the test.
To read the file, disconnect the battery too: it keeps the DAPLink chip
powered, and the STeaMi drive lists the file as it was when that chip
started. Then plug in the USB cable and open BATTERY.CSV on the drive
(without a battery the gauge does not answer, so the program stops before
appending anything). Each line is also printed to the console while USB
is connected.

The DAPLink chip keeps a single file: a new run appends to it, and the
seconds start again from 0. Set ERASE_FLASH_ON_START to True to start from
an empty file (erasing a full flash takes about 20 s).

The BQ27441 and the DAPLink chip both sit on the STeaMi internal I2C bus.
Port of the Arduino battery_logger example.
"""

from time import sleep_ms, ticks_diff, ticks_ms

from bq27441 import BQ27441
from daplink_bridge import DaplinkBridge
from daplink_bridge.const import DAPLINK_BRIDGE_WHO_AM_I_VAL
from daplink_flash import DaplinkFlash
from machine import I2C

# One line a minute: about 25 bytes, so a day takes about 36 KB of the
# 8 MB flash.
LOG_PERIOD_MS = 60000

# Set to True to erase the DAPLink flash on startup (DESTRUCTIVE).
ERASE_FLASH_ON_START = False

HEADER = "seconds,voltage_mv,charge_percent,current_ma,remaining_mah"


def halt(message):
    """Print a message and stop: the logger cannot work without the gauge
    or the flash."""
    print(message)
    raise SystemExit


i2c = I2C("I2CINT")

try:
    fuel_gauge = BQ27441(i2c)
except OSError:
    fuel_gauge = None

if fuel_gauge is None:
    halt("BQ27441 not detected - check wiring.")

bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

try:
    bridge_found = bridge.device_id() == DAPLINK_BRIDGE_WHO_AM_I_VAL
except OSError:
    bridge_found = False

if not bridge_found:
    halt("DAPLink bridge not found.")

if ERASE_FLASH_ON_START:
    # clear_flash() does not wait for the end of the erase: read_sector()
    # waits for it, and an erased file reads 0xFF.
    try:
        flash.clear_flash()
        erased = flash.read_sector(0)[0] == 0xFF
    except OSError:
        erased = False
    if not erased:
        halt("Could not erase the file.")

try:
    flash.set_filename("BATTERY", "CSV")
except OSError:
    halt("Could not name the file.")

# The file ends at its first 0xFF byte: when the very first byte is 0xFF,
# the file is empty and needs the CSV header. (read(1) would return that
# raw byte, not stop at it.) If the read fails, write the header anyway,
# as the Arduino example does.
try:
    file_empty = flash.read_sector(0)[0] == 0xFF
except OSError:
    file_empty = True

if file_empty:
    try:
        flash.write_line(HEADER)
    except OSError:
        print("Write failed (flash full?).")

print("Logging to BATTERY.CSV every minute.")

start_ms = ticks_ms()

while True:
    try:
        line = "{},{},{},{},{}".format(
            ticks_diff(ticks_ms(), start_ms) // 1000,
            fuel_gauge.voltage_mv(),
            fuel_gauge.state_of_charge(),
            fuel_gauge.current_average(),
            fuel_gauge.capacity_remaining(),
        )
    except OSError:
        # The gauge stops answering when the battery is removed: skip this
        # line and try again at the next period.
        print("BQ27441 read failed.")
        sleep_ms(LOG_PERIOD_MS)
        continue

    try:
        flash.write_line(line)
    except OSError:
        print("Write failed (flash full?).")
    else:
        print("Logged: " + line)

    sleep_ms(LOG_PERIOD_MS)
