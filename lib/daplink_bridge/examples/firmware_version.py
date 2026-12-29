"""Display the release of the DAPLink firmware of the STeaMi board."""

from daplink_bridge import DaplinkBridge
from machine import I2C

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)

print("=== DAPLink firmware ===")
version = bridge.firmware_version()
if version is None:
    print("Version unknown: this DAPLink firmware is older than the")
    print("I2C version command (GET_VERSION), or the bridge did not answer.")
    print("Update the DAPLink firmware to read its release here.")
else:
    release, date = version
    print("Release: ", bridge.firmware_release_name())
    print("Number:  ", release)
    print("Date:    ", date)
