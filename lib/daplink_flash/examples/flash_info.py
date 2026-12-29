"""Display DAPLink Flash bridge status and filename."""

from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

print("=== DAPLink Flash Info ===")
print("WHO_AM_I: 0x{:02X}".format(bridge.device_id()))
print("STATUS:   0x{:02X}".format(bridge._status()))
print("ERROR:    0x{:02X}".format(bridge._error()))
print("Busy:    ", bridge.busy())

# A file that was never named has an erased name zone: get_filename()
# raises UnicodeError (a ValueError) on its 0xFF bytes.
try:
    name, ext = flash.get_filename()
    print("Filename: {}.{}".format(name, ext))
except ValueError:
    print("Filename: (never named)")
