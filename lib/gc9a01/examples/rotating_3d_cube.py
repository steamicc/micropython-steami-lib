"""Draw a 3D cube turning on two axes, in perspective, on the STeaMi V1c screen."""

import math

from gc9a01 import GC9A01
from machine import SPI, Pin

# Palette indexes (gc9a01.PALETTE)
BLACK = 0
RED = 7
YELLOW = 9
CYAN = 10

CUBE = (
    (-1, -1, -1),
    (1, -1, -1),
    (1, 1, -1),
    (-1, 1, -1),
    (-1, -1, 1),
    (1, -1, 1),
    (1, 1, 1),
    (-1, 1, 1),
)

EDGES = (
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
)

# back face, front face, then the four edges joining them
EDGE_COLORS = (RED, CYAN, YELLOW)

spi = SPI(1)
dc = Pin("DATA_COMMAND_DISPLAY")
cs = Pin("CS_DISPLAY")
rst = Pin("RST_DISPLAY")

display = GC9A01(spi, dc, cs, rst)
display.init()

screen_x = [0] * 8
screen_y = [0] * 8
angle = 0.0

try:
    while True:
        display.fill(BLACK)

        sin_a = math.sin(angle)
        cos_a = math.cos(angle)
        sin_b = math.sin(angle * 0.7)
        cos_b = math.cos(angle * 0.7)

        for i, (x, y, z) in enumerate(CUBE):
            x1 = x * cos_a - z * sin_a
            z1 = x * sin_a + z * cos_a
            y1 = y * cos_b - z1 * sin_b
            z2 = y * sin_b + z1 * cos_b + 4.0

            screen_x[i] = 120 + int(x1 * 110.0 / z2)
            screen_y[i] = 120 + int(y1 * 110.0 / z2)

        for i, (a, b) in enumerate(EDGES):
            display.line(screen_x[a], screen_y[a], screen_x[b], screen_y[b], EDGE_COLORS[i // 4])

        display.show()
        angle += 0.08
except KeyboardInterrupt:
    pass
finally:
    display.fill(BLACK)
    display.show()
