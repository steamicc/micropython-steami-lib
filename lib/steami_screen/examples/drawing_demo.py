"""Draw the primitives gallery on the screen, as the Arduino Drawing example.

Panel edge, gauge arcs, text with accents, rectangles, a disc, a triangle and
a line: the same scene as the Arduino example, drawn with the pixel
primitives of the screen (pixel coordinates, origin at the top left).

Runs on every release: V1a/V1b have a 128 px screen with 16 grey levels, V1c a
240 px colour screen. The scene is laid out from screen.center and
screen.radius, so it fits either panel.

The console shows how long show() takes, every 2 s.

If there is no screen (an unknown board, or not enough RAM), the console
says why and the program stops.
"""

from time import sleep_ms, ticks_diff, ticks_us

from steami import Screen
from steami_screen import BLUE, DARK, GRAY, GREEN, LIGHT, RED, WHITE, YELLOW
from steami_screen.const import GRID_DARK

screen = Screen()


def draw_gallery():
    cx, cy = screen.center
    r = screen.radius
    # s scales the gauge strokes; text() follows the panel's font by itself.
    s = screen.k
    screen.clear()
    screen.circle(cx, cy, r - 1, DARK)  # panel edge
    screen.arc(cx, cy, r - 4 * s, 225, 270, GRID_DARK, 6 * s)  # gauge track
    screen.arc(cx, cy, r - 4 * s, 225, 135, GREEN, 6 * s)  # half fill
    name = "STeaMi"
    screen.text(name, at=(cx - screen.text_width(name) // 2, cy - r // 2), color=WHITE)
    temp = "20°C é"
    y = cy - r // 2 + screen.text_height() * 3 // 2
    screen.text(temp, at=(cx - screen.text_width(temp) // 2, y), color=YELLOW)
    screen.rect(cx - r // 2, cy - r // 8, r // 3, r // 4, LIGHT)
    screen.rect(cx - r // 2 + 2, cy - r // 8 + 2, r // 3 - 4, r // 4 - 4, BLUE, fill=True)
    screen.circle(cx + r // 3, cy, r // 8, RED, fill=True)
    screen.triangle(
        cx - r // 4, cy + r // 2, cx + r // 4, cy + r // 2, cx, cy + r // 4, YELLOW, fill=True
    )
    screen.line(cx - r // 2, cy + r // 6, cx + r // 2, cy + r // 6, GRAY)
    screen.show()


if not screen.begin():  # allocate the frame buffer early in the program
    print("No screen:", screen.error())
else:
    draw_gallery()
    try:
        while True:
            start = ticks_us()
            screen.show()
            print("show(): {} us".format(ticks_diff(ticks_us(), start)))
            sleep_ms(2000)
    except KeyboardInterrupt:
        pass
    finally:
        screen.clear()
        screen.show()
