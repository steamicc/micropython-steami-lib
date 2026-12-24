"""Mock tests of the public arc(), triangle() and text_width() of steami_screen.

They are the MicroPython side of Arduino's SteamiDisplay arc(), triangle()
and textWidth(), used by the Drawing example (drawing_demo.py). arc() is
compared pixel by pixel with a model of the Arduino arc() (outer radius r,
thickness width, 0 degrees at noon, clockwise). Pixels are read from the real
gc9a01 driver frame (palette indexes).
"""

import math
import sys

import pytest

from tests.fake_machine import FakePin, FakeSPI
from tests.runner.executor import cleanup_driver, load_driver_mock

WHITE_RGB = (255, 255, 255)
WHITE = 5  # its palette index in the gc9a01 frame


@pytest.fixture
def mods():
    load_driver_mock("steami_screen", None)
    module, _ = load_driver_mock("gc9a01", None)
    yield sys.modules["steami_screen"], module
    cleanup_driver("gc9a01")
    cleanup_driver("steami_screen")


@pytest.fixture
def panel(mods):
    """new(size) -> (Screen, raw driver) on a fresh black frame."""
    steami_screen, driver = mods

    def new(size=240):
        raw = driver.GC9A01(FakeSPI(1), FakePin("dc"), FakePin("cs"), width=size, height=size)
        return steami_screen.Screen(steami_screen.GC9A01Display(raw)), raw

    return new


def lit(raw):
    """{(x, y): palette index} of every non-black pixel of the GS4_HMSB frame."""
    out = {}
    row = (raw.width + 1) // 2
    for i, b in enumerate(raw.buffer):
        if b:
            y, x = divmod(i, row)
            if b >> 4:
                out[(2 * x, y)] = b >> 4
            if b & 15:
                out[(2 * x + 1, y)] = b & 15
    return out


def q14(f, deg):
    return round(16384 * f(math.radians(deg)))


def arduino_arc(size, cx, cy, r, start, sweep, width):
    """The pixels of Arduino's arc(cx, cy, r, start, sweep, c, width) on a size px panel.

    The ring 4 (dx^2 + dy^2) in [(2 ri - 1)^2, (2 r + 1)^2], ri = r - width + 1
    (no hole when ri <= 0), cut to sectors of at most 180 degrees (0 at noon,
    clockwise, y down), each kept by two cross products of Q14 rays.
    """
    if sweep <= 0 or width <= 0 or r < 0:
        return set()
    ri = max(0, r - width + 1)
    outer, inner = (2 * r + 1) ** 2, (2 * ri - 1) ** 2
    sectors = []
    if sweep < 360:
        e = start + sweep
        m = start + 180 if sweep > 180 else e
        bounds = [(start, m)] + ([(m, e)] if m != e else [])
        for s, t in bounds:
            sectors.append(
                (q14(math.sin, s), -q14(math.cos, s), q14(math.sin, t), -q14(math.cos, t))
            )
    out = set()
    for y in range(size):
        for x in range(size):
            dx, dy = x - cx, y - cy
            d = 4 * (dx * dx + dy * dy)
            if d > outer or (ri and d < inner):
                continue
            if sweep >= 360 or any(
                sx * dy - sy * dx >= 0 and dx * ey - dy * ex >= 0 for sx, sy, ex, ey in sectors
            ):
                out.add((x, y))
    return out


# (cx, cy, r) as fractions of the size, then start, sweep and width.
ARCS = (
    (0.5, 0.5, 0.45, 225, 270, 6),  # the gauge track of drawing_demo.py on 128 px
    (0.5, 0.5, 0.45, 225, 135, 12),  # its half fill on 240 px
    (0.5, 0.5, 0.4, 0, 360, 1),
    (0.5, 0.5, 0.4, 0, 400, 7),
    (0.5, 0.5, 0.3, 90, 90, 4),
    (0.5, 0.5, 0.3, 270, 181, 5),
    (0.5, 0.5, 0.2, 45, 1, 3),
    (0.5, 0.5, 0.2, -30, 60, 2),
    (0.5, 0.5, 0.1, 0, 300, 50),  # thicker than r: a sector of a disc
    (0.5, 0.5, 0.0, 0, 360, 3),
    (0.05, 0.03, 0.4, 135, 270, 11),  # partly off the panel
    (0.95, 0.98, 0.4, 0, 300, 10),
)


@pytest.mark.parametrize("size", (128, 240))
@pytest.mark.parametrize("cx,cy,r,start,sweep,width", ARCS)
def test_mock_arc_matches_the_arduino_arc(panel, size, cx, cy, r, start, sweep, width):
    s, raw = panel(size)
    args = (int(cx * size), int(cy * size), int(r * size), start, sweep)
    s.arc(*args, WHITE_RGB, width)
    px = lit(raw)
    assert set(px) == arduino_arc(size, *args, width)
    assert set(px.values()) <= {WHITE}


@pytest.mark.parametrize("size", (128, 240))
@pytest.mark.parametrize("width", (1, 3, 7, 13))
def test_mock_arc_odd_width_is_the_gauge_arc(panel, size, width):
    # An odd width is the ring of _draw_arc (the gauge's), centred on
    # r - width // 2, with its angles 90 degrees earlier (0 at 3 o'clock).
    c = size // 2
    r = c - 6
    s, raw = panel(size)
    s.arc(c, c, r, 225, 270, WHITE_RGB, width)
    new = bytes(raw.buffer)
    s, raw = panel(size)
    s._draw_arc(c, c, r - width // 2, 135, 270, WHITE_RGB, width)
    assert new == bytes(raw.buffer)


@pytest.mark.parametrize("bad", ({"sweep": 0}, {"sweep": -10}, {"width": 0}, {"r": -1}))
def test_mock_arc_draws_nothing_for_an_empty_ring(panel, bad):
    args = {"r": 50, "sweep": 90, "width": 4}
    args.update(bad)
    s, raw = panel()
    s.arc(120, 120, args["r"], 0, args["sweep"], WHITE_RGB, args["width"])
    assert not lit(raw)


def test_mock_arc_default_is_one_pixel_white(panel):
    s, raw = panel()
    s.arc(120, 120, 50, 0, 360)
    px = lit(raw)
    assert set(px) == arduino_arc(240, 120, 120, 50, 0, 360, 1)
    assert set(px.values()) == {WHITE}


def test_mock_arc_starts_at_noon_and_turns_clockwise(panel):
    # 0 to 90 degrees: the top right quarter only (y down).
    s, raw = panel()
    s.arc(120, 120, 60, 0, 90, WHITE_RGB, 5)
    px = lit(raw)
    assert px
    assert all(x >= 120 and y <= 120 for x, y in px)
    assert (120, 60) in px  # noon
    assert (180, 120) in px  # 3 o'clock


@pytest.mark.parametrize("size", (128, 240))
def test_mock_triangle_outline_is_its_three_lines(panel, size):
    pts = (10, 20, size - 15, size // 2, size // 3, size - 5)
    s, raw = panel(size)
    s.triangle(*pts, WHITE_RGB)
    new = bytes(raw.buffer)
    s, raw = panel(size)
    x0, y0, x1, y1, x2, y2 = pts
    s.line(x0, y0, x1, y1, WHITE_RGB)
    s.line(x1, y1, x2, y2, WHITE_RGB)
    s.line(x2, y2, x0, y0, WHITE_RGB)
    assert new == bytes(raw.buffer)
    # The outline leaves the inside black.
    assert (sum(pts[0::2]) // 3, sum(pts[1::2]) // 3) not in lit(raw)


@pytest.mark.parametrize("size", (128, 240))
def test_mock_triangle_fill_is_the_compass_triangle(panel, size):
    # fill=True is _fill_triangle, the triangle of compass() and watch().
    pts = (size // 2, size // 4, size // 4, size * 3 // 4, size * 3 // 4, size * 3 // 4)
    s, raw = panel(size)
    s.triangle(*pts, WHITE_RGB, fill=True)
    new = bytes(raw.buffer)
    s, raw = panel(size)
    s._fill_triangle(*pts, WHITE_RGB)
    assert new == bytes(raw.buffer)
    assert (size // 2, size // 2) in lit(raw)


@pytest.mark.parametrize("size", (128, 240))
def test_mock_disc_off_the_screen_draws_nothing(panel, size):
    mid = size // 2
    s, raw = panel(size)
    for center in ((size + 40, mid), (-40, mid), (mid, size + 40), (mid, -40)):
        s.circle(*center, 20, WHITE_RGB, fill=True)
    assert lit(raw) == {}


@pytest.mark.parametrize("size", (128, 240))
def test_mock_disc_across_the_edge_is_cut(panel, size):
    # Its centre is 5 px beyond the right edge: only its rows that reach the screen are drawn.
    mid = size // 2
    s, raw = panel(size)
    s.circle(size + 5, mid, 20, WHITE_RGB, fill=True)
    px = lit(raw)
    assert (size - 1, mid) in px
    assert (size - 1, mid + 20) not in px
    assert all((x - size - 5) ** 2 + (y - mid) ** 2 <= 400 for x, y in px)


def test_mock_triangle_defaults_to_a_white_outline(panel):
    s, raw = panel()
    s.triangle(10, 10, 100, 10, 50, 80)
    px = lit(raw)
    assert set(px.values()) == {WHITE}
    assert (50, 40) not in px


@pytest.mark.parametrize("size", (128, 240))
def test_mock_text_width_is_8_px_per_character_and_scale(panel, size):
    # As Arduino textWidth(): glyphs * 8 * scale on both panels, characters
    # and not UTF-8 bytes; a scale below 1 counts as 1.
    s, _ = panel(size)
    assert s.text_width("STeaMi") == 48
    assert s.text_width("STeaMi", 2) == 96
    assert s.text_width("20°C é") == 48
    assert s.text_width("") == 0
    assert s.text_width("ab", 0) == 16


@pytest.mark.parametrize("size", (128, 240))
@pytest.mark.parametrize("scale", (1, 2))
def test_mock_text_width_holds_the_drawn_text(panel, size, scale):
    s, raw = panel(size)
    s.text("STeaMi", at=(20, 30), color=WHITE_RGB, scale=scale)
    xs = [x for x, _ in lit(raw)]
    assert xs
    assert min(xs) >= 20
    assert max(xs) < 20 + s.text_width("STeaMi", scale)
