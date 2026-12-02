"""Turn the picture by 180 degrees every 2 seconds on the STeaMi V1c screen."""

from time import sleep_ms

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
WHITE = 5
RED = 7
BLUE = 8
YELLOW = 9

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()


def draw_screen(rotated):
    # Draw into the frame only: the caller sends it.
    display.fill(BLACK)
    label = "Rotated" if rotated else "Normal"
    # Characters of the framebuf font are 8x8 pixels.
    display.text(label, 120 - len(label) * 4, 40, WHITE)
    # arrow pointing to the top of the screen
    display.line(120, 60, 100, 90, YELLOW)
    display.line(120, 60, 140, 90, YELLOW)
    display.fill_rect(116, 60, 9, 70, YELLOW)
    # red square on the left, blue square on the right
    display.fill_rect(50, 140, 40, 40, RED)
    display.fill_rect(150, 140, 40, 40, BLUE)


rotated = False
draw_screen(rotated)
display.show()

try:
    while True:
        sleep_ms(2000)
        rotated = not rotated
        draw_screen(rotated)
        # rotate() sends the frame with the new orientation: one frame
        # per toggle, no show() needed
        display.rotate(rotated)
        print("Rotated 180 degrees" if rotated else "Normal orientation")
except KeyboardInterrupt:
    pass
finally:
    display.fill(BLACK)
    display.rotate(False)
