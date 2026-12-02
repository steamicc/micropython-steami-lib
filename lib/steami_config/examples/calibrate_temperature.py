"""Calibrate the temperature sensors of the board against its reference sensor.

The reference is the BME280 on a V1c and the WSEN-HIDS on a V1a/V1b. Every
other temperature sensor gets an offset so that it reads like the reference.
The offsets are stored in the persistent config zone, under the keys that
both the MicroPython and the Arduino libraries read ("bme", or "hid" and
"pad", plus "mag" and "ism"), and survive power cycles. The legacy "hts" key
of older versions of this tool is removed, never written.

Same steps, checks and messages as calibrate_temperature.ino, the Arduino
example of the same name, with these differences:

- the call quoted for an unknown release (``Steami.begin("V1c")`` here,
  ``Steami.begin(SteamiRelease::V1C)`` in Arduino) and the word "example"
  ("sketch" in Arduino);
- a bus error while the config zone is read (``OSError``): this example
  stops on the traceback when it opens the zone, before anything is
  written, and prints "The config zone could not be read back." at the
  verification. The Arduino bridge returns what it could read instead,
  which the sketch takes for an empty zone or for a zone that does not
  hold valid JSON.

A sensor that answered at startup but whose reading then fails stops the
tool: nothing is saved.

Leave the board a few minutes at a stable room temperature, away from any
heat source, before running it.

Note: this example assumes the drivers are frozen into the firmware.
Use ``make micropython-firmware && make micropython-deploy`` to build a
firmware with the latest drivers before running this script.
"""

from time import sleep_ms

from daplink_bridge import DaplinkBridge
from daplink_bridge.const import DAPLINK_BRIDGE_WHO_AM_I_VAL
from steami import Release, Steami
from steami_config import SteamiConfig, SteamiConfigSaveError


def bridge_detected(bridge):
    """True when the DAPLink bridge answers with its WHO_AM_I value."""
    try:
        return bridge.device_id() == DAPLINK_BRIDGE_WHO_AM_I_VAL
    except OSError:
        return False


def read_temperature(sensor):
    """Return a reading of sensor in C, or None when it fails on the bus (NAN in Arduino)."""
    try:
        return sensor.temperature()
    except OSError:
        return None


def open_config(bridge, config, found_at_startup):
    """Load the config zone; True when it can be used, False after printing why not.

    The example reads the zone itself, as calibrate_temperature.ino does:
    Steami.config() gives None for a missing zone, but also after a failed
    read at startup or for a zone that is not a JSON object, so it cannot
    tell why. A failed read looks like an empty zone, which save() would
    then write over the other settings: an empty zone is read again before
    it is trusted, refused when the board found settings in it at startup
    (found_at_startup), and a zone that does not hold valid JSON is refused
    (load() would give an empty config).
    """
    if not bridge_detected(bridge):
        print("DAPLink bridge not detected.")
        return False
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


release = Steami.begin()
if release == Release.UNKNOWN:
    print('Unknown board release: call Steami.begin("V1c") (or "V1b", "V1a").')
    raise SystemExit

bridge = DaplinkBridge(Steami.i2c())  # the board's internal I2C bus
config = SteamiConfig(bridge)
board_config = Steami.config()  # what the board read from the zone at startup
if not open_config(bridge, config, board_config is not None and not board_config.is_empty()):
    raise SystemExit

# (config name, driver); the reference comes first.
if release == Release.V1C:
    sensors = [("bme280", Steami.bme280())]
else:
    sensors = [("wsen_hids", Steami.wsen_hids()), ("wsen_pads", Steami.wsen_pads())]
sensors += [("lis2mdl", Steami.lis2mdl()), ("ism330dl", Steami.ism330dl())]

ref_name, ref = sensors[0]
if ref is None:
    print("The reference sensor {} does not answer.".format(ref_name))
    raise SystemExit

# Measure without any calibration, then let ISM330DL and LIS2MDL take a sample.
for _, sensor in sensors:
    if sensor is not None:
        sensor.set_temp_offset(0.0)
sleep_ms(200)

ref_temp = read_temperature(ref)
if ref_temp is None:
    print("The reference sensor {} does not answer.".format(ref_name))
    raise SystemExit
print("Board {}, reference {}: {:.2f} C".format(release, ref_name, ref_temp))
config.set_temperature_calibration(ref_name, gain=1.0, offset=0.0)
# steami reads the legacy "hts" entry when "hid" is the identity: drop it.
config.clear_temperature_calibration("hts221")

for name, sensor in sensors[1:]:
    if sensor is None:
        print("  {:10s}: does not answer, skipped".format(name))
        continue
    raw = read_temperature(sensor)
    if raw is None:
        # It answered at startup: stop rather than save the others alone,
        # which would hide the failure.
        print("  {:10s}: read failed, nothing saved.".format(name))
        raise SystemExit
    offset = ref_temp - raw
    config.set_temperature_calibration(name, gain=1.0, offset=offset)
    print("  {:10s}: {:.2f} C -> offset {:+.2f}".format(name, raw, offset))

if not save_config(config):
    raise SystemExit
print("\nCalibration saved.")

# Verify: read the config zone back and apply it.
try:
    config.load_strict()
except (OSError, ValueError):
    print("The config zone could not be read back.")
    raise SystemExit from None
print("\nVerification (after reload):")
for name, sensor in sensors:
    value = None
    if sensor is not None:
        config.apply_temperature_calibration(sensor)
        value = read_temperature(sensor)
    if value is None:
        print("  {:10s}: does not answer".format(name))
    else:
        print("  {:10s}: {:.2f} C".format(name, value))
