"""Calibrate ISM330DL accelerometer bias and save to persistent config.

This example measures accelerometer offsets while the board is lying flat.
The computed offsets (ox, oy, oz) are stored in the config zone and
survive power cycles.

Instructions:
- Place the board flat and still (screen up)
- Wait for measurement

Nothing is saved when the average reading is not that of a board flat and
screen up (about (0, 0, -1 g)).

Same checks and messages as the Arduino example of the same name.
"""

from time import sleep_ms

from daplink_bridge import DaplinkBridge
from ism330dl import ISM330DL
from machine import I2C
from steami import Steami
from steami_config import SteamiConfig, SteamiConfigSaveError

# Flat, screen up, the ISM330DL reads about (0, 0, -1 g) (measured on a V1c).
# A board that is tilted, standing on an edge or screen down reads further
# than this on some axis, and its "bias" would hold the tilt (screen down
# gives oz close to 2 g): nothing is saved then.
FLAT_TOLERANCE_G = 0.15
# Above this az, in g, the board lies screen down (about +1 g).
SCREEN_DOWN_G = 0.5


def open_config(bridge, config, found_at_startup):
    """Load the config zone; True when it can be used, False after printing why not.

    The zone is read by the example itself, and a failed first read looks
    like an empty zone, which save() would then write over the other
    settings: an empty zone is read again before it is trusted, refused when
    the board found settings in it at startup (found_at_startup), and a zone
    that does not hold valid JSON is refused (load() would give an empty
    config).
    """
    if not bridge.has_config_zone():
        print("No config zone: update the DAPLink firmware of the board.")
        return False
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
        try:
            config.load_strict()
        except ValueError:
            print("The config zone does not hold valid JSON: nothing changed.")
            return False
        if not config.is_empty():
            return True
    if found_at_startup:
        print(
            "The config zone reads empty, but the board read it at startup: "
            "nothing changed, reset the board and try again."
        )
        return False
    print("The config zone is empty: a new one is written.")
    return True


def save_config(config):
    """Save config; True once saved, False after printing why it failed.

    save() erases the config zone, then writes it: when the write fails
    after the erase, the zone is left empty or partial, and the settings it
    held are lost unless they are saved again. They are still in memory, so
    save again before giving up.
    """
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
            print("Saving again...")
        try:
            config.save()
            return True
        except SteamiConfigSaveError as err:
            print("\nSave failed: {}.".format(err))
            if not err.zone_may_be_empty:
                print("The config zone was not changed: nothing saved.")
                return False
    print(
        "The config zone may now be empty: the settings it held (board name, "
        "revision, calibrations) are lost and must be saved again. Run this "
        "example again; if it reports that the zone does not hold valid "
        "JSON, erase the zone first with the erase_config example."
    )
    return False


def is_flat_screen_up(ax, ay, az):
    """True when the averaged reading, in g, is that of a board flat, screen up."""
    return (
        abs(ax) <= FLAT_TOLERANCE_G
        and abs(ay) <= FLAT_TOLERANCE_G
        and abs(az + 1.0) <= FLAT_TOLERANCE_G
    )


# --- Init ---

# The board's internal I2C bus. The timeout (in us) is longer than the 500 ms
# the DAPLink chip may take to answer: a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
config = SteamiConfig(bridge)
board_config = Steami.config()  # what the board read from the zone at startup
if not open_config(bridge, config, board_config is not None and not board_config.is_empty()):
    raise SystemExit

imu = ISM330DL(i2c)

print("=== Accelerometer Calibration ===\n")
print("Place the board flat (screen up) and keep it still...")
sleep_ms(2000)

# --- Step 1: Collect samples ---

samples = 100
sx = sy = sz = 0.0

for _ in range(samples):
    ax, ay, az = imu.acceleration_g()
    sx += ax
    sy += ay
    sz += az
    sleep_ms(20)

ax = sx / samples
ay = sy / samples
az = sz / samples

print("\nMeasured average:")
print("  ax = {:.3f} g".format(ax))
print("  ay = {:.3f} g".format(ay))
print("  az = {:.3f} g".format(az))

if not is_flat_screen_up(ax, ay, az):
    print("\nThe board is not lying flat, screen up: nothing saved.")
    if az > SCREEN_DOWN_G:
        print("It lies screen down: turn it over.")
    print(
        "Lay the board on a level table, screen up (az close to -1 g, ax and "
        "ay close to 0), keep it still, and run the example again."
    )
    raise SystemExit

# Expected resting orientation: flat, screen up -> (0, 0, -1g)
ox = ax
oy = ay
oz = az + 1.0
# Flat, screen up → expected (0,0,-1g), so Z offset = measured - (-1g) = az + 1.0
# because gravity points downward while the sensor Z axis is defined positive downward

print("\nComputed offsets:")
print("  ox = {:.3f} g".format(ox))
print("  oy = {:.3f} g".format(oy))
print("  oz = {:.3f} g".format(oz))

# --- Step 2: Save to config zone ---

config.set_accelerometer_calibration(ox=ox, oy=oy, oz=oz)
if not save_config(config):
    raise SystemExit

print("\nCalibration saved to config zone.")

# --- Step 3: Verify after reload ---

config2 = SteamiConfig(bridge)
config2.load()

imu2 = ISM330DL(i2c)
config2.apply_accelerometer_calibration(imu2)

print("\nApplied offsets after reload:")
ox2, oy2, oz2 = imu2.get_accel_offset()
print("  ox = {:.3f} g".format(ox2))
print("  oy = {:.3f} g".format(oy2))
print("  oz = {:.3f} g".format(oz2))

print("\nVerification (5 corrected readings):")
for i in range(5):
    ax, ay, az = imu2.acceleration_g()
    print("  {}: ax={:.3f} ay={:.3f} az={:.3f}".format(i + 1, ax, ay, az))
    sleep_ms(500)

print("\nDone! Calibration is stored and will be restored at next boot.")
