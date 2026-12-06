"""Display the release of the DAPLink firmware of the STeaMi board."""

from daplink_bridge import DaplinkBridge
from machine import I2C

i2c = I2C("I2CINT")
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
