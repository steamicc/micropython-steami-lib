"""Tell from the sign of the current whether the battery is charging, and
show the charge on the screen: the state as the title, the charge in
percent, a progress bar, the current and an estimate of the time left to
full (charging) or to empty (on battery).

The gauge reports a positive average current while the battery charges
and a negative one while it discharges. Within +/-5 mA (the gauge's own
deadband) the battery is idle: full, or charged and discharged at the
same rate.

The same program runs on every release: the screen is steami.Screen, the
SSD1327 OLED (128 px, 16 grey levels) on V1a/V1b and the round GC9A01
colour TFT (240 px) on V1c. The screen lays itself out for the panel it
finds. The state is also printed to the console every second.

Plug and unplug the USB cable to see the state change: the average
current takes a few seconds to settle.

screen.begin() comes first: the V1c frame buffer is 115 200 bytes in one
block, and it is easiest to get while the heap is still empty. The
BQ27441 sits on the STeaMi internal I2C bus and only answers when a
battery is connected.
Port of the Arduino charging_monitor example.
"""

from time import sleep_ms

from bq27441 import BQ27441
from machine import I2C
from steami import Screen
from steami_screen import GREEN, LIGHT, RED, WHITE, YELLOW

screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

# Below this current, in either direction, the battery is idle.
IDLE_CURRENT_MA = 5
REFRESH_PERIOD_MS = 1000

# Longer estimates show as ">99h": at a few mA the estimate runs to days.
LONGEST_DURATION_MIN = 99 * 60 + 59


def format_duration(minutes):
    """Return "1h25", "40min" or ">99h" for a duration in minutes.

    The format stays short: the longest line, "empty 99h59" (11
    characters), fits on the bottom line of the 128 px screen of V1a/V1b,
    which cuts longer lines.
    """
    if minutes > LONGEST_DURATION_MIN:
        return ">99h"
    if minutes >= 60:
        return "{}h{:02d}".format(minutes // 60, minutes % 60)
    return "{}min".format(minutes)


def show_no_gauge():
    """Show that the gauge does not answer."""
    screen.clear()
    screen.title("Battery")
    screen.text("No gauge", at="CENTER", color=RED)
    screen.show()


def read_state():
    """Read the gauge and return (title, percent, bar colour, current, eta)."""
    current_ma = fuel_gauge.current_average()
    percent = fuel_gauge.state_of_charge()

    title = "Idle"
    bar_color = LIGHT
    eta = ""

    if current_ma > IDLE_CURRENT_MA:
        title = "Charging"
        bar_color = GREEN
        # Time to full: the capacity still missing at the present current.
        full = fuel_gauge.capacity_full()
        remaining = fuel_gauge.capacity_remaining()
        if full > remaining:
            eta = "full " + format_duration((full - remaining) * 60 // current_ma)
    elif current_ma < -IDLE_CURRENT_MA:
        title = "On battery"
        bar_color = RED if percent <= 20 else YELLOW
        # Time to empty: the capacity left at the present current.
        remaining = fuel_gauge.capacity_remaining()
        eta = "empty " + format_duration(remaining * 60 // -current_ma)
    elif percent >= 100:
        title = "Full"
        bar_color = GREEN

    return title, percent, bar_color, "{:+d} mA".format(current_ma), eta


i2c = I2C("I2CINT")

try:
    fuel_gauge = BQ27441(i2c)
except OSError:
    fuel_gauge = None

if fuel_gauge is None:
    print("BQ27441 not detected - check wiring.")
    show_no_gauge()
    raise SystemExit

while True:
    try:
        title, percent, bar_color, current, eta = read_state()
    except OSError:
        # The gauge stops answering when the battery is removed: try again
        # at the next refresh.
        print("BQ27441 read failed.")
        show_no_gauge()
        sleep_ms(REFRESH_PERIOD_MS)
        continue

    screen.clear()
    screen.title(title)
    # y_offset -12 (128 px units) for both, as the ScreenBattery example of
    # the Arduino board library: value, bar and two subtitle lines fit together.
    screen.value(percent, unit="%", at="CENTER", color=WHITE, scale=2, y_offset=-12)
    screen.bar(percent, max_val=100, y_offset=-12, color=bar_color)
    screen.subtitle(current, eta)
    screen.show()

    if eta:
        print("{}, {} %, {}, {}".format(title, percent, current, eta))
    else:
        print("{}, {} %, {}".format(title, percent, current))

    sleep_ms(REFRESH_PERIOD_MS)
