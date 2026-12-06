"""Digital compass example using LIS2MDL and the steami_screen compass widget.

Flat compass: a 2D calibration (rotate the board flat), then the heading and
its cardinal direction, printed to the console and drawn as a dynamic compass
on the board screen with the Screen widget.

The screen is steami.Screen: the SSD1327 OLED on V1a/V1b, the round GC9A01
TFT on V1c.
"""

from time import sleep_ms

from lis2mdl import LIS2MDL
from machine import I2C
from steami import Screen

# Hardware Initialization
screen = Screen()
screen.begin()  # allocate the frame buffer early in the program

i2c = I2C("I2CINT")
mag = LIS2MDL(i2c)
mag.set_continuous(50)
mag.set_heading_filter(0.2)

try:
    # Calibration Phase
    screen.clear()
    screen.title("COMPASS")
    screen.text("Calibrating...")
    screen.subtitle("Rotate", "flat")
    screen.show()
    sleep_ms(1000)

    print("Rotate the board flat in a full circle for calibration for about 25 seconds...")
    try:
        mag.calibrate_minmax_2d(samples=1000, delay_ms=20)
    except OSError:
        print("Read error: calibration not changed.")
    else:
        if mag.unturned_axis(flat=True):
            print("An axis was not turned enough: reset the board and try again.")
        else:
            print("Calibration done.")

    print("Rotate the board flat in a full circle for best results.")
    print("heading_deg,direction")

    # Main Compass Loop
    while True:
        heading_deg = mag.heading_flat_only()
        direction = mag.direction_label(heading_deg)

        print("{:.1f},{}".format(heading_deg, direction))

        # Drawing Phase (Delegated entirely to the steami_screen widget)
        screen.clear()
        screen.compass(heading_deg)
        screen.show()

        sleep_ms(250)

except KeyboardInterrupt:
    pass
finally:
    # Clean up: blank the screen on exit
    screen.clear()
    screen.show()
