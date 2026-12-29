"""Erase the DAPLink config zone, after a confirmation on the buttons.

The config zone holds the board name and revision, the calibrations (the
temperature, magnetometer and accelerometer ones) and the boot counter.
Erasing it loses them all: the board reads its settings from the zone again
only once a calibrate_* example has written a new one.

Use it when a calibrate_* example refuses the zone ("The config zone does
not hold valid JSON"): a zone that no longer holds valid JSON can only be
written again once it is erased.

The example says what it is going to do on the serial port, then waits 10 s
for a press: A erases the zone, B (or any other button, or no press at all)
cancels, and nothing is erased.

Same checks and messages as the Arduino example of the same name.
"""

from daplink_bridge import DaplinkBridge
from machine import I2C
from steami import Buttons

CONFIRM_TIMEOUT_MS = 10000

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
bridge = DaplinkBridge(I2C("I2CINT", timeout=600_000))
buttons = Buttons()
buttons.begin()  # A, B and MENU work even when the D-pad does not answer

print("=== Erase the config zone ===\n")

if not bridge.has_config_zone():
    print("No config zone: update the DAPLink firmware of the board.")
    raise SystemExit

print(
    "This erases the whole DAPLink config zone: the board name and revision, "
    "the calibrations and the boot counter are lost."
)
print("Press A within 10 s to erase it; B (or no press) cancels.")

pressed = buttons.wait_for_press(CONFIRM_TIMEOUT_MS)
if pressed is None:
    print("No press for 10 s: nothing erased.")
    raise SystemExit
if pressed != "A":
    print("Cancelled: nothing erased.")
    raise SystemExit

print("Erasing the config zone...")
try:
    bridge.clear_config()
    error = None
except OSError as err:
    error = err
if error is not None:
    print("The erase failed ({}): the zone may be partly erased.".format(error))
    print("Run this example again.")
    raise SystemExit
print("Config zone erased: it is empty now. Run a calibrate_* example to write a new one.")
