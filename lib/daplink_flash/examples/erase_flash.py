"""Erase all data from the flash memory."""

from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C

# Wait longer than the 500 ms the DAPLink chip may take to answer (in us):
# a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

# A file that was never named has an erased name zone: get_filename()
# raises UnicodeError (a ValueError) on its 0xFF bytes.
try:
    name, ext = flash.get_filename()
    print("Current file: {}.{}".format(name, ext))
except ValueError:
    print("Current file: (never named)")

print("Erasing flash...")
flash.clear_flash()
# clear_flash() does not wait for the end of the erase (about 20 s for a
# full flash): read_sector() waits for it, and an erased file reads 0xFF.
erased = flash.read_sector(0)[0] == 0xFF

if erased:
    print("Done. Flash is empty.")
else:
    print("Erase may have failed: the first byte is not 0xFF.")
print("ERROR: 0x{:02X}".format(bridge._error()))
