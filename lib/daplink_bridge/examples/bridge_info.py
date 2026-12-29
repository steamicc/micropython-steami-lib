"""Print what the DAPLink I2C bridge reports.

The example shows the bridge identity (WHO_AM_I), its busy flag and error
register, whether the firmware has the 1 KB config zone, then the text
stored in that zone (the STeaMi Config JSON on a configured board), with a
dot for each byte that is not printable. It only reads: nothing is written
to the flash or to the config zone.

On an older firmware without the config zone, the zone is not read: such
firmwares lock up until the board is unplugged when they receive a config
command, and the driver never sends one to them.

Port of the Arduino bridge_info example.
"""

from daplink_bridge import DaplinkBridge
from daplink_bridge.const import (
    CONFIG_SIZE,
    DAPLINK_BRIDGE_WHO_AM_I_VAL,
    ERROR_BAD_PARAM,
    ERROR_CMD_FAILED,
)
from machine import I2C

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
bridge = DaplinkBridge(I2C("I2CINT", timeout=600_000))


def printable(data):
    """Return the bytes as text, one dot for each byte that is not printable."""
    return "".join(chr(b) if 0x20 <= b <= 0x7E else "." for b in data)


print("=== DAPLink bridge info ===")

try:
    device_id = bridge.device_id()
except OSError:
    device_id = None

if device_id != DAPLINK_BRIDGE_WHO_AM_I_VAL:
    found = "no answer" if device_id is None else "0x{:02X}".format(device_id)
    print(
        "DAPLink bridge not found (WHO_AM_I {}, expected 0x{:02X}).".format(
            found, DAPLINK_BRIDGE_WHO_AM_I_VAL
        )
    )
    raise SystemExit

print("Address:     0x{:02X}".format(bridge.address))
print("WHO_AM_I:    0x{:02X}".format(device_id))

try:
    busy = "yes" if bridge.busy() else "no"
except OSError:
    busy = "(no answer)"
print("Busy:        " + busy)

# Reading the error register clears it. The firmware also clears its
# "last command failed" bit on any later command, register reads included,
# so this usually reads 0x00.
try:
    error = bridge.read_error()
except OSError:
    error = None
if error is None:
    print("Error:       (no answer)")
else:
    line = "Error:       0x{:02X}".format(error)
    if error & ERROR_BAD_PARAM:
        line += " bad-parameter"
    if error & ERROR_CMD_FAILED:
        line += " command-failed"
    print(line)

if not bridge.has_config_zone():
    print("Config zone: no (older firmware: update DAPLink to use it)")
    raise SystemExit
print("Config zone: yes, {} bytes".format(CONFIG_SIZE))

# The stored data ends at the first 0xFF byte (erased flash). read_config()
# reads the whole zone or raises OSError: it never returns part of it.
try:
    zone = bridge.read_config()
    failure = None
except OSError as err:
    zone = None
    failure = err
if failure is not None:
    print("Stored:      read failed ({})".format(failure))
    raise SystemExit

if not zone:
    print("Stored:      0 bytes (empty zone)")
else:
    print("Stored:      {} bytes".format(len(zone)))
    print(printable(zone))
