"""Calibrate the temperature sensors of the board against its reference sensor.

The reference is the BME280 on a V1c and the WSEN-HIDS on a V1a/V1b. Every
other temperature sensor gets an offset so that it reads like the reference.
The offsets are stored in the persistent config zone, under the keys that
both the MicroPython and the Arduino libraries read ("bme", or "hid" and
"pad", plus "mag" and "ism"), and survive power cycles. The legacy "hts" key
of older versions of this tool is removed, never written.

Same checks and messages as the Arduino example of the same name.

Leave the board a few minutes at a stable room temperature, away from any
heat source, before running it.

Note: this example assumes the drivers are frozen into the firmware.
Use ``make micropython-firmware && make micropython-deploy`` to build a
firmware with the latest drivers before running this script.
"""

from time import sleep_ms

from steami import Release, Steami
from steami_config import SteamiConfigSaveError


def open_config(config):
    """Reload the config zone; True when it can be used, False after printing why not.

    Steami.config() read the zone at startup; the example reads it again
    itself. A failed read looks like an empty zone, which save() would then
    write over the other settings: an empty zone is read again before it is
    trusted, refused when the board found settings in it at startup, and a
    zone that does not hold valid JSON is refused (load() would give an
    empty config).
    """
    found_at_startup = not config.is_empty()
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

config = Steami.config()
if config is None:
    print("No config zone: update the DAPLink firmware of the board.")
    raise SystemExit
if not open_config(config):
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

ref_temp = ref.temperature()
print("Board {}, reference {}: {:.2f} C".format(release, ref_name, ref_temp))
config.set_temperature_calibration(ref_name, gain=1.0, offset=0.0)
# steami reads the legacy "hts" entry when "hid" is the identity: drop it.
config.clear_temperature_calibration("hts221")

for name, sensor in sensors[1:]:
    if sensor is None:
        print("  {:10s}: does not answer, skipped".format(name))
        continue
    raw = sensor.temperature()
    offset = ref_temp - raw
    config.set_temperature_calibration(name, gain=1.0, offset=offset)
    print("  {:10s}: {:6.2f} C -> offset {:+.2f}".format(name, raw, offset))

if not save_config(config):
    raise SystemExit
print("\nCalibration saved.")

# Verify: read the config zone back and apply it.
config.load()
print("\nVerification (after reload):")
for name, sensor in sensors:
    if sensor is not None:
        config.apply_temperature_calibration(sensor)
        print("  {:10s}: {:6.2f} C".format(name, sensor.temperature()))
