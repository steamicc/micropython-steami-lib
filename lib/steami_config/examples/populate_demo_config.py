"""Populate the config zone with demo values for testing, after a confirmation.

WARNING: This overwrites all persistent configuration data
(board info, calibrations, boot counter) with fictitious values.
Only use for testing or demonstration purposes.

The board then reads its revision from the zone: 131 (V1c), so a V1a or a
V1b is taken for a V1c until the zone is erased (erase_config.py) or a
right revision is written. Run show_config.py first and note what it
prints, to write the values back afterwards.

The example says what it is going to do on the serial port, then waits
10 s for a press: A writes the demo values, B (or any other button, or no
press at all) cancels, and nothing is written.

Same values, confirmation and messages as populate_demo_config.ino, the
Arduino example of the same name. The Arduino sketch also checks the zone
before the write and saves again after a failed save().
"""

from daplink_bridge import DaplinkBridge
from machine import I2C
from steami import Buttons
from steami_config import SteamiConfig

CONFIRM_TIMEOUT_MS = 10000

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
config = SteamiConfig(bridge)
buttons = Buttons()
buttons.begin()  # A, B and MENU work even when the D-pad does not answer

print("=== Populate the config zone with demo values ===\n")
print(
    "This replaces the whole DAPLink config zone with fictitious values: the board name "
    "and revision, the calibrations and the boot counter are lost."
)
print(
    "The board then applies the demo calibrations to its sensors and reads revision 131 "
    "(V1c) from the zone."
)
print("Press A within 10 s to write them; B (or no press) cancels.")

pressed = buttons.wait_for_press(CONFIRM_TIMEOUT_MS)
if pressed is None:
    print("No press for 10 s: nothing written.")
    raise SystemExit
if pressed != "A":
    print("Cancelled: nothing written.")
    raise SystemExit

# Board info
config.board_revision = 131  # series V1c (schematic index C1)
config.board_name = "STeaMi Demo Board"

# Temperature calibration (example values)
config.set_temperature_calibration("bme280", gain=1.01, offset=-0.5)
config.set_temperature_calibration("lis2mdl", gain=0.99, offset=+0.2)
config.set_temperature_calibration("ism330dl", gain=1.00, offset=0.0)
config.set_temperature_calibration("wsen_hids", gain=1.02, offset=-0.3)
config.set_temperature_calibration("wsen_pads", gain=0.98, offset=+0.4)

# Magnetometer calibration
config.set_magnetometer_calibration(
    hard_iron_x=+10.5,
    hard_iron_y=-3.2,
    hard_iron_z=+1.7,
    soft_iron_x=1.02,
    soft_iron_y=0.97,
    soft_iron_z=1.05,
)

# Accelerometer calibration
config.set_accelerometer_calibration(
    ox=+0.01,
    oy=-0.02,
    oz=+0.03,
)

# Boot counter
config.set_boot_count(42)

# Save everything
config.save()

print("Demo config written. Run show_config.py to verify.")
