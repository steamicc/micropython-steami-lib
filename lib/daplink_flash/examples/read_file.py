"""Read and display the current file stored on flash."""

from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

PREVIEW_BYTES = 1024

# A file that was never named has an erased name zone: get_filename()
# raises UnicodeError (a ValueError) on its 0xFF bytes.
try:
    name, ext = flash.get_filename()
    print("Reading file: {}.{}".format(name, ext))
except ValueError:
    print("Reading file: (never named)")
print()

# read() without a length scans up to 8 MB; one sector takes 200 ms.
# Read a bounded preview, which ends at the first 0xFF.
content = flash.read(PREVIEW_BYTES).split(b"\xff")[0]
if len(content) == 0:
    print("(empty)")
else:
    print(content.decode())
    print("---")
    print("{} bytes (first {} bytes at most)".format(len(content), PREVIEW_BYTES))
