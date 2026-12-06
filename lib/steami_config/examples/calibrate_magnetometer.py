"""Calibrate the LIS2MDL magnetometer using the steami_screen UI.

This example walks through the full calibration flow:

- press MENU to start the calibration,
- rotate the board in all directions while samples are acquired,
- compute hard-iron offsets and soft-iron scale factors,
- refuse a failed acquisition and an axis the board was not turned enough
  on (nothing saved),
- save the calibration to persistent SteamiConfig storage,
- reload and verify the calibration survives a fresh config load.

Instructions and a countdown are displayed on the board screen
(steami.Screen: the SSD1327 OLED on V1a/V1b, the round GC9A01 TFT on V1c).

Same checks and messages as the Arduino example of the same name.
"""

import gc
from time import sleep_ms

from daplink_bridge import DaplinkBridge
from lis2mdl import LIS2MDL
from machine import I2C, Pin
from steami import Screen, Steami
from steami_config import SteamiConfig, SteamiConfigSaveError

# --- Config zone ---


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


# --- Hardware init ---

screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

i2c = I2C("I2CINT")

btn_menu = Pin("MENU_BUTTON", Pin.IN, Pin.PULL_UP)

bridge = DaplinkBridge(i2c)
config = SteamiConfig(bridge)
board_config = Steami.config()  # what the board read from the zone at startup
if not open_config(bridge, config, board_config is not None and not board_config.is_empty()):
    raise SystemExit

mag = LIS2MDL(i2c)
config.apply_magnetometer_calibration(mag)


# --- Helpers ---


def wait_menu():
    while btn_menu.value() == 1:
        sleep_ms(10)
    while btn_menu.value() == 0:
        sleep_ms(10)


def text_centered(text, y):
    """Draw text centred horizontally, its top at row y (real pixels)."""
    char_w = screen.width // screen.max_chars  # 8 px on 128 and on 240
    screen.text(text, at=(screen.width // 2 - len(text) * char_w // 2, y))


def text_rows(lines, y):
    """Draw centred lines from row y down, spaced by the text height.

    y is in 128 px units (scaled with screen.u), so that the block keeps its
    place inside the circle on 128 and 240 px.
    """
    y = screen.u(y)
    row_h = screen.text_height() + screen.u(3)
    for line in lines:
        text_centered(line, y)
        y += row_h


def show_intro():
    screen.clear()
    screen.title("COMPAS")

    text_rows(("Tournez la", "carte dans", "toutes les", "directions"), 36)
    screen.subtitle("MENU pour", "demarrer")

    screen.show()


def show_progress(remaining):
    screen.clear()
    screen.title("COMPAS")

    screen.value(remaining, unit="s", label="Acquisition...")
    screen.subtitle("Tournez", "la carte")

    screen.show()


def show_message(*lines):
    screen.clear()
    screen.title("COMPAS")
    screen.subtitle(*lines)
    screen.show()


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


def show_results(readings):
    screen.clear()
    screen.title("COMPAS")

    text_centered("Resultats:", screen.u(30))
    text_rows(["{}: {} deg".format(i + 1, int(h)) for i, h in enumerate(readings)], 42)
    screen.text("Termine !", at="S")
    screen.show()


# --- Step 1: Instructions ---

samples = 600
delay = 20
total_sec = (samples * delay) // 1000

print("=== Magnetometer Calibration ===\n")

show_intro()

print("Press MENU to start, then turn the board in every direction.")
wait_menu()
print("Acquisition for {} s: keep turning the board...".format(total_sec))


# --- Step 2: Acquisition ---

xmin = ymin = zmin = 1e9
xmax = ymax = zmax = -1e9

acquired = True
try:
    for s in range(samples):
        x, y, z = mag.magnetic_field()

        xmin = min(xmin, x)
        xmax = max(xmax, x)
        ymin = min(ymin, y)
        ymax = max(ymax, y)
        zmin = min(zmin, z)
        zmax = max(zmax, z)

        if s % 50 == 0:
            remaining = total_sec - (s * delay) // 1000
            show_progress(remaining)

        sleep_ms(delay)
except OSError:
    # All or nothing: no calibration is computed from a partial acquisition.
    acquired = False
if not acquired:
    print(
        "\nAcquisition failed: a reading of the LIS2MDL failed during the "
        "{} s, so no calibration was computed. The config zone was not "
        "changed: nothing saved. Run the example again.".format(total_sec)
    )
    show_message("Echec de la", "mesure", "Rien sauve")
    raise SystemExit


# --- Compute calibration ---

mag.x_off = (xmax + xmin) / 2.0
mag.y_off = (ymax + ymin) / 2.0
mag.z_off = (zmax + zmin) / 2.0

mag.x_scale = (xmax - xmin) / 2.0 or 1.0
mag.y_scale = (ymax - ymin) / 2.0 or 1.0
mag.z_scale = (zmax - zmin) / 2.0 or 1.0

# A board left still gives a valid but useless calibration: offsets equal to
# the field and scales equal to the noise range, so a random heading. Refuse
# an axis that barely moved.
axis = SteamiConfig.unturned_magnetometer_axis(mag.x_scale, mag.y_scale, mag.z_scale)
if axis is not None:
    print(
        "\nThe board was not turned enough on axis {}: nothing saved, turn it "
        "in every direction. Run the example again.".format(axis)
    )
    show_message("Axe " + axis + " pas", "assez tourne", "Rien sauve")
    raise SystemExit

print("Calibration complete!")


# --- Step 3: Save ---

show_message("Sauvegarde...")

config.set_magnetometer_calibration(
    hard_iron_x=mag.x_off,
    hard_iron_y=mag.y_off,
    hard_iron_z=mag.z_off,
    soft_iron_x=mag.x_scale,
    soft_iron_y=mag.y_scale,
    soft_iron_z=mag.z_scale,
)

if not save_config(config):
    show_message("Echec de la", "sauvegarde")
    raise SystemExit
sleep_ms(500)


# --- Step 4: Verify ---

show_message("Sauvegarde OK", "", "Verification...")

gc.collect()

config2 = SteamiConfig(bridge)
config2.load()

mag2 = LIS2MDL(i2c)
config2.apply_magnetometer_calibration(mag2)

print("Verification (5 readings, board flat):")

readings = []

for i in range(5):
    heading = mag2.heading_flat_only()
    readings.append(heading)

    screen.clear()
    screen.title("COMPAS")
    screen.value(int(heading), unit="deg", label="Mesure {}".format(i + 1))
    screen.show()

    print("  Reading {}: {:.1f} deg".format(i + 1, heading))
    sleep_ms(500)


# --- Done ---

show_results(readings)

print("\nDone! Calibration stored.")
