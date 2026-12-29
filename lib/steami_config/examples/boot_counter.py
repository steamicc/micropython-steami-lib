"""
Boot counter example.
Each time the board boots,
it increments the boot count
and saves it to non-volatile storage.

Nothing is saved when the config zone cannot be read reliably: save()
erases the whole zone, so a failed read would wipe the calibrations.
"""

from time import sleep_ms

from daplink_bridge import DaplinkBridge
from machine import I2C
from steami import Steami
from steami_config import SteamiConfig, SteamiConfigSaveError

# --- Hardware init ---
# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)

# Old DAPLink firmwares lock up on the config commands: probe first.
if not bridge.has_config_zone():
    print("No config zone: update the DAPLink firmware of the board.")
    raise SystemExit

config = SteamiConfig(bridge)
board_config = Steami.config()  # what the board read from the zone at startup
found_at_startup = board_config is not None and not board_config.is_empty()

# A failed read looks like an empty zone: read again before trusting it.
for attempt in range(3):
    if attempt:
        sleep_ms(200)
    try:
        config.load_strict()
    except ValueError:
        print("The config zone does not hold valid JSON: nothing changed.")
        raise SystemExit from None
    if not config.is_empty():
        break
else:
    if found_at_startup:
        print("The config zone reads empty but held settings at startup: nothing changed.")
        raise SystemExit

# --- Boot counter logic ---
config.increment_boot_count()

# Save updated value
try:
    config.save()
except SteamiConfigSaveError as err:
    print("Save failed:", err)
    raise SystemExit from None

# Read and display
count = config.get_boot_count()

print("Boot count:", count)
