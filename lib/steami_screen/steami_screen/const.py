"""Constants for the steami_screen module."""

from micropython import const

# --- Color constants (RGB tuples) ---
# Grays map to exact SSD1327 levels: gray4 * 17 gives R=G=B
BLACK = (0, 0, 0)
DARK = (102, 102, 102)  # gray4=6
GRAY = (153, 153, 153)  # gray4=9
LIGHT = (187, 187, 187)  # gray4=11
WHITE = (255, 255, 255)  # gray4=15

# Accent colors (used on color displays, degrade gracefully to gray on SSD1327)
GREEN = (119, 255, 119)
RED = (255, 85, 85)
BLUE = (85, 85, 255)
YELLOW = (255, 255, 85)

# Internal grid color (graph middle line, bar track)
GRID_DARK = (51, 51, 51)

# Grey minimum contrast (Arduino STEAMI_MIN_CONTRAST): on a grey panel, a
# widget foreground over the widget's own background is at least this many
# grey4 levels above it (BLUE and DARK are both grey4 6).
STEAMI_MIN_CONTRAST = const(4)

# --- Faces, in pixels of the 240 px screen (centre 120, 120) ---
# 6 bytes per shape, drawn in order:
# - a ring sector: cx, cy, outer radius, inner radius (0: a disc or a pie),
#   start / 2, sweep / 2, in degrees from 3 o'clock, clockwise. With the two
#   radii swapped, it is drawn in black;
# - a thick bar: x0, y0, x1, y1, width, 255.
# The eyes are those of the boot screen (steami/_boot.py).
FACES = {
    "happy": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x7f\x2e\x20\x61\x4c\x78\x84\x3e\x30\x13\x34",
    "sad": b"\x3d\x7f\x2e\x20\x61\x30\xb3\x7f\x2e\x20\x7d\x30\x78\xe8\x3e\x30\x74\x26",
    "surprised": b"\x3d\x70\x22\x14\x00\xb4\xb3\x70\x22\x14\x00\xb4\x78\xba\x16\x08\x00\xb4",
    "sleeping": b"\x3d\x5c\x2e\x20\x0f\x3c\xb3\x5c\x2e\x20\x0f\x3c\x78\xb6\x0a\x00\x00\xb4",
    "angry": b"\x3d\x7f\x2e\x20\x83\x2a\xb3\x7f\x2e\x20\x61\x2a\x50\x8c\x0b\x00\x00\xb4\xa0\x8c\x0b\x00\x00\xb4\x78\xe8\x3e\x30\x74\x26",
    "love": b"\x2d\x6a\x12\x00\x00\xb4\x4d\x6a\x12\x00\x00\xb4\x3d\x94\x29\x00\x71\x2c\xa3\x6a\x12\x00\x00\xb4\xc3\x6a\x12\x00\x00\xb4\xb3\x94\x29\x00\x71\x2c\x78\x84\x3e\x30\x13\x34",
    "skull": b"\x78\x66\x42\x00\x00\xb4\x78\x98\x2a\x00\x00\xb4\x5d\x6a\x00\x14\x00\xb4\x93\x6a\x00\x14\x00\xb4\x78\x7c\x00\x14\x1f\x1c\x78\x66\x46\x5e\x24\x02\x78\x66\x46\x5e\x2c\x02\x78\x66\x46\x5e\x34\x02",
    "neutral": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x7f\x2e\x20\x61\x4c\x54\xb1\x9c\xb1\x0e\xff",
    "wink": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x4a\x2e\x20\x0f\x3c\x78\x84\x3e\x30\x13\x34",
    "joy": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x7f\x2e\x20\x61\x4c\x78\x96\x2e\x00\x00\x5a",
    "silly": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x7f\x2e\x20\x61\x4c\x4e\xa5\xa2\xa5\x0e\xff\x8a\xab\x17\x00\x00\x5a",
    "confused": b"\x3d\x7f\x2e\x20\x61\x4c\xb3\x7f\x2e\x20\x61\x4c\x56\xbc\x9a\xa6\x0e\xff",
    "cool": b"\x12\x64\xde\x64\x0e\xff\x3d\x68\x28\x00\x00\x5a\xb3\x68\x28\x00\x00\x5a\x78\x84\x3e\x30\x19\x28",
    "yes": b"\x46\x7c\x68\x9e\x14\xff\x68\x9e\xb0\x52\x14\xff\x68\x9e\x0a\x00\x00\xb4",
    "no": b"\x4e\x4e\xa2\xa2\x14\xff\xa2\x4e\x4e\xa2\x14\xff",
    "heart": b"\x5a\x64\x22\x00\x00\xb4\x96\x64\x22\x00\x00\xb4\x78\xbc\x57\x00\x73\x28",
}

# --- Framebuf built-in font dimensions ---
STEAMI_CHAR_W = const(8)
STEAMI_CHAR_H = const(8)

# --- Default screen dimensions (SSD1327) ---
STEAMI_DEFAULT_WIDTH = const(128)
STEAMI_DEFAULT_HEIGHT = const(128)

# --- Number text: a float from this magnitude up (NaN and infinities
# included) shows "--" in value(), the gauge and graph labels and graph's
# current value (Arduino SteamiValue and integerText()).
STEAMI_NUMBER_LIMIT = const(1000000000)

# --- Round-screen fitting (k > 1), in 128 px cells or units ---
# A title row is lowered for at most a 13-cell text: the N/S row cap.
STEAMI_TITLE_CAP_CELLS = const(13)
# value(): gap between a W/E half region and the centre; what CENTER, N and S
# keep off the available width.
STEAMI_VALUE_SIDE_GAP = const(3)
STEAMI_VALUE_FIT_MARGIN = const(4)
# value(): gap between the label cell (12 px tall on 240) and the value top.
STEAMI_VALUE_LABEL_GAP = const(4)
# menu(): a row is shown when the chord at its cells holds this many cells.
STEAMI_MENU_ROW_CELLS = const(12)

# --- Gauge widget ---
STEAMI_GAUGE_START_ANGLE = const(135)
STEAMI_GAUGE_SWEEP = const(270)
# When k > 1, the outer edge of the ring is radius - u(this).
STEAMI_GAUGE_RING_INSET = const(4)

# --- Graph widget layout ---
STEAMI_GRAPH_MARGIN = const(15)
STEAMI_GRAPH_X_OFFSET = const(6)
STEAMI_GRAPH_Y = const(38)
STEAMI_GRAPH_HEIGHT = const(52)
STEAMI_GRAPH_VALUE_Y = const(31)
STEAMI_GRAPH_DASH = const(3)
STEAMI_GRAPH_GAP = const(3)
# When k > 1, the axis labels' gap to the top, their line and the axis.
STEAMI_GRAPH_LABEL_PAD = const(2)

# --- Menu widget ---
# The bar of the selected item starts this far above its row.
STEAMI_MENU_BAR_PAD = const(2)

# --- Watch widget: half width of the hand bases ---
STEAMI_WATCH_HOUR_HALF_W = const(3)
STEAMI_WATCH_MINUTE_HALF_W = const(2)
