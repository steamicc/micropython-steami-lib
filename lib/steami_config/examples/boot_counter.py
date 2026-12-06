"""
Boot counter example.
Each time the board boots,
it increments the boot count
and saves it to non-volatile storage.
"""

from daplink_bridge import DaplinkBridge
from machine import I2C
from steami_config import SteamiConfig

# --- Hardware init ---
i2c = I2C("I2CINT")
bridge = DaplinkBridge(i2c)

config = SteamiConfig(bridge)
config.load()

# --- Boot counter logic ---
config.increment_boot_count()

# Save updated value
config.save()

# Read and display
count = config.get_boot_count()

print("Boot count:", count)
