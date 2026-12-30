"""Golden test: the 128 px drawing calls of every steami_screen widget.

The calls are recorded at the raw driver level: a recording raw display is
wrapped in the real SSD1327Display, inside a Screen. The recorded colours are
the grey4 ints the panel receives, and the scaled text goes through
SSD1327Display.draw_scaled_text. The reference JSON was recorded before the
GC9A01 scaling rule. The SSD1327 output may change only to improve the
drawing, and every change to the 128 px golden is justified: the gauge entry
was re-recorded when the arc became a scanline ring sector (solid rings, about
60 edge pixels per call changed). The accents entry was added when accented
letters were folded to one 8x8 cell (they were two checkerboards, 16 px, for
one counted cell) and '°' drawn with the Arduino 8x8 degree glyph (it was two
checkerboards); no other entry changed. The graph_empty_nan entry was added
when graph() drew "--" for an empty history or a NaN last value (#463); the
graph entry gained only that "--" call for its graph([]) case. The value and accents
entries were re-recorded when value() took the real width of its text (#351):
draw_scaled_text has been a true zoom since #398, but value() still halved
the width, so the value was 2 * scale px per character right of its anchor.
Only the x of the value glyphs changed, by that amount (4 px per character at
scale 2; at="N" did not move); the label and unit calls are unchanged and no
other entry changed. The bar, gauge and menu entries were re-recorded for the
grey minimum contrast (#437, Arduino 5.10): only colours changed. The bar
track is GRID_DARK (3, was DARK 6, 5 calls) and the color=5 fill over it is
lifted to 7 (1 call); the color=5 gauge fill over its DARK track is lifted to
10 (217 calls); the color=5 selected menu text over its DARK bar is lifted to
10 (1 call). No coordinate and no other entry changed.
The compass entry was re-recorded when the rose turned
by -heading so that the needle shows north (#436, as Arduino): its compass(0)
calls are unchanged, compass(45) and compass(200) moved their letters, ticks
and needle; no other entry changed.
The gauge entry was re-recorded when the fill sweep was rounded to the
nearest degree, halves up, as Arduino's lroundf (it was truncated by int()):
only gauge(25, arc_width=8) changed, 67.5 degrees now drawing 68 instead of
67, so the end of its fill grew by one degree (3 calls replaced by 5 in
colour 11, rows 39 to 43). No other call and no other entry changed.
The graph and graph_empty_nan entries were re-recorded when the axis labels
moved inside the box, as at 240 px and as Arduino's drawGraphLabel() (#715):
they were left of the axis, so a 4-digit label started at x -4 and lost its
first digit. Only the label text calls changed (7 in graph, 3 in
graph_empty_nan), now at x 24, below the top or above their line; no other
call and no other entry changed.
The face_normal and face_bitmap entries were re-recorded when face() took the
yellow of the idle eyes, (255, 255, 0), as its default colour instead of LIGHT:
only the colour of their calls changed, grey 11 to 14 (84 and 26 calls); no
coordinate and no other entry changed.
The circle, compass and watch entries were re-recorded when the circles and
the triangles took the fill_rect of the driver with the colour converted once:
each horizontal line and each pixel is now a fill_rect of the same pixels; no
other entry changed.
The face_normal and face_compact entries were re-recorded when the built-in
faces became vector shapes in the style of the idle eyes, with nine new faces
and the skull (#891). face_bitmap, a custom 8x8 bitmap, is unchanged, and so is
every other entry.
The menu and accents entries were re-recorded when the menu items were centred,
as at 240 px and as Arduino: the ">" marker is now a call of its own, and only
the x of the menu texts changed; no other entry changed.

Regenerate (only on purpose): STEAMI_GOLDEN_WRITE=1 python3 -m pytest <this file>
The writer rewrites every entry the same way, so `git diff` must show only the
entries meant to change.
"""

import json
import os
import sys
import types
from pathlib import Path

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

GOLDEN = Path(__file__).parent / "golden" / "steami_screen_128.json"


class RawDisplay:
    """Records every raw drawing call (what an SSD1327 driver would receive)."""

    def __init__(self):
        self.calls = []
        self.width = 128
        self.height = 128

    def fill(self, color):
        self.calls.append(("fill", color))

    def pixel(self, x, y, color):
        self.calls.append(("pixel", x, y, color))

    def text(self, text, x, y, color):
        self.calls.append(("text", text, x, y, color))

    def line(self, x1, y1, x2, y2, color):
        self.calls.append(("line", x1, y1, x2, y2, color))

    def fill_rect(self, x, y, w, h, color):
        self.calls.append(("fill_rect", x, y, w, h, color))

    def rect(self, x, y, w, h, color):
        self.calls.append(("rect", x, y, w, h, color))

    def show(self):
        self.calls.append(("show",))


class _GlyphFrameBuffer:
    """Tiny MONO_HLSB framebuf: text() lights a deterministic pattern per char.

    Test-local on purpose: the shared stub draws no glyph, and this keeps the
    golden independent of any later stub change.
    """

    def __init__(self, buffer, width, height, fmt):
        self.pixels = {}

    def fill(self, col):
        self.pixels = {}

    def text(self, string, x, y, col=1):
        code = ord(string[0])
        for py in range(8):
            for px in range(8):
                if (code * (px + 1) + py * 3) % 3 == 0:
                    self.pixels[(x + px, y + py)] = col

    def pixel(self, x, y, col=None):
        return self.pixels.get((x, y), 0)


AT_POSITIONS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW", "CENTER")
FACES = (
    "happy",
    "sad",
    "surprised",
    "sleeping",
    "angry",
    "love",
    "skull",
    "neutral",
    "wink",
    "joy",
    "silly",
    "confused",
    "cool",
    "yes",
    "no",
    "heart",
)
NAN = float("nan")

# Each script receives a Screen and draws with fixed arguments.
SCRIPTS = {
    "title": lambda s: (s.title("Hello"), s.title("A long title here", color=5)),
    "value": lambda s: (
        s.value(23.5),
        s.value(42, unit="C"),
        s.value(7, unit="%", label="Hum", color=3),
        s.value(1, at="W"),
        s.value(2, at="E", unit="cm"),
        s.value(3, at="N"),
        s.value(88, scale=3, y_offset=5),
        s.value(5, unit="V", y_offset=-10, scale=1),
    ),
    "subtitle": lambda s: (
        s.subtitle("one line"),
        s.subtitle("first", "second"),
        s.subtitle("a", "bb", "ccc", color=3),
        s.subtitle(),
    ),
    "bar": lambda s: (
        s.bar(0),
        s.bar(50),
        s.bar(100, y_offset=12, color=5),
        s.bar(150, max_val=100),
        s.bar(3, max_val=0),
    ),
    "gauge": lambda s: (
        s.gauge(0),
        s.gauge(50),
        s.gauge(100, color=5),
        s.gauge(-5, min_val=-10, max_val=40),
        s.gauge(25, arc_width=8),
        s.gauge(1500, min_val=0, max_val=3000),
    ),
    "graph": lambda s: (
        s.graph([10, 30, 20, 70, 55, 90]),
        s.graph([5], min_val=0, max_val=10),
        s.graph([], min_val=0, max_val=2000),
        s.graph([0, 1000, 2000], min_val=0, max_val=2000, color=5),
    ),
    "graph_empty_nan": lambda s: (
        s.graph([], min_val=0, max_val=100, color=5),
        s.graph([10, 30, NAN], color=5),
        s.graph([10, NAN, 30, 70], color=5),
        s.graph([NAN, NAN, NAN], color=5),
    ),
    "menu": lambda s: (
        s.menu(["Temperature", "Humidity", "Pressure"], selected=1),
        s.menu(["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"], selected=7),
        s.menu(["Only"], selected=0, color=5),
    ),
    "compass": lambda s: (s.compass(0), s.compass(45), s.compass(200, color=5)),
    "watch": lambda s: (
        s.watch(10, 10),
        s.watch(3, 45, 30),
        s.watch(23, 59, 59, color=5),
    ),
    "face_normal": lambda s: [s.face(name) for name in FACES],
    "face_compact": lambda s: [s.face(name, compact=True, color=5) for name in FACES],
    "face_bitmap": lambda s: (
        s.face((0x3C, 0x42, 0xA5, 0x81, 0xA5, 0x99, 0x42, 0x3C)),
        s.face("unknown"),
    ),
    "text_at": lambda s: [s.text("Hi", at=at) for at in AT_POSITIONS],
    "text_at_scaled": lambda s: [s.text("Hi", at=at, scale=2, color=3) for at in AT_POSITIONS],
    "text_xy": lambda s: (
        s.text("xy", at=(10, 20)),
        s.text("big", at=(30, 40), scale=3, color=5),
        s.text("", at="N"),
    ),
    "line": lambda s: (s.line(0, 0, 127, 127), s.line(10, 20, 100, 20, color=3)),
    "circle": lambda s: (
        s.circle(64, 64, 30),
        s.circle(40, 50, 10, color=3, fill=True),
        s.circle(100, 100, 0),
    ),
    "rect": lambda s: (
        s.rect(10, 10, 50, 30),
        s.rect(20, 60, 40, 20, color=3, fill=True),
    ),
    "pixel": lambda s: (s.pixel(5, 6), s.pixel(127, 127, 3)),
    "clear": lambda s: (s.clear(), s.clear(7), s.show()),
    "accents": lambda s: (
        s.title("Été"),
        s.subtitle("élève", "Ÿ"),
        s.text("23°C", at="NE"),
        s.value("Été", unit="°C"),
        s.value(21.5, unit="°C", label="Températ"),
        s.menu(["Réglages", "Données"], selected=0),
        s.text("°", at=(3, 100), scale=2),
    ),
}


def _jsonable(value):
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    return value


def record_calls(widget_name):
    """Replay the scripted calls of one widget on a 128x128 raw display behind SSD1327Display."""
    return record(SCRIPTS[widget_name])


def record(script):
    """Replay script(screen) on a 128x128 raw display behind SSD1327Display."""
    module, _ = load_driver_mock("steami_screen", None)
    try:
        fake_framebuf = types.ModuleType("framebuf")
        fake_framebuf.MONO_HLSB = 3
        fake_framebuf.FrameBuffer = _GlyphFrameBuffer
        sys.modules["framebuf"] = fake_framebuf
        raw = RawDisplay()
        display = sys.modules["steami_screen"].SSD1327Display(raw)
        script(module.Screen(display))
        return [_jsonable(call) for call in raw.calls]
    finally:
        cleanup_driver("steami_screen")


def _write_golden():
    data = {name: record_calls(name) for name in SCRIPTS}
    GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for name, calls in data.items():
        body = ",\n".join("  " + json.dumps(call) for call in calls)
        lines.append(f"{json.dumps(name)}: [\n{body}\n]")
    GOLDEN.write_text("{\n" + ",\n".join(lines) + "\n}\n")


if os.environ.get("STEAMI_GOLDEN_WRITE") == "1":
    _write_golden()


@pytest.mark.parametrize("widget", sorted(SCRIPTS))
def test_mock_ssd1327_output_unchanged(widget):
    golden = json.loads(GOLDEN.read_text())
    calls = record_calls(widget)
    assert calls, "script drew nothing"
    assert calls == golden[widget]


def test_mock_golden_covers_every_script():
    assert set(json.loads(GOLDEN.read_text())) == set(SCRIPTS)


# graph() with an empty history or NaN values (#463, Arduino 5.9: "-- if NAN",
# "0 or 1 point draws the frame and the value only", "NAN points are skipped
# (gap in the curve)"). Box x 21, y 38, w 92, h 52 on 128; the value text
# WHITE (15) centred on cx 64 at row 31, so a 2-character text at x 56, as
# "90" in the graph entry. The curve is drawn in colour 5.
FRAME_128 = (["line", 21, 38, 21, 90, 6], ["line", 21, 90, 112, 90, 6])


def _values(calls):
    return [c for c in calls if c[0] == "text" and c[4] == 15]


def _curve(calls):
    return [c for c in calls if c[0] == "line" and c[5] == 5]


def test_mock_graph_empty_history_draws_frame_and_dashes_at_128():
    calls = record(lambda s: s.graph([], min_val=0, max_val=100, color=5))
    assert _values(calls) == [["text", "--", 56, 31, 15]]
    for line in FRAME_128:
        assert line in calls
    assert _curve(calls) == []


def test_mock_graph_nan_last_value_shows_dashes_at_128():
    # Points x 21, 67, 113 (step 46); 10 -> row int(90 - 5.2) = 84, 30 -> 74.
    calls = record(lambda s: s.graph([10, 30, NAN], color=5))
    assert _values(calls) == [["text", "--", 56, 31, 15]]
    assert _curve(calls) == [["line", 21, 84, 67, 74, 5]]


@pytest.mark.parametrize(("last", "row"), ((float("inf"), 38), (float("-inf"), 90)))
def test_mock_graph_infinite_last_value_shows_dashes_at_128(last, row):
    # An infinite last value has no integer part: "--", like NaN. Its point
    # is kept and clamped to the top (inf) or the bottom (-inf) of the box.
    calls = record(lambda s: s.graph([10, 30, last], color=5))
    assert _values(calls) == [["text", "--", 56, 31, 15]]
    assert _curve(calls) == [["line", 21, 84, 67, 74, 5], ["line", 67, 74, 113, row, 5]]


def test_mock_graph_nan_in_the_middle_leaves_a_gap_at_128():
    # Points x 21, 51, 82, 113 (step 92 / 3); the NaN point 1 is skipped and
    # point 0 has no neighbour left: only 30 (row 74) -> 70 (row 53) is drawn.
    calls = record(lambda s: s.graph([10, NAN, 30, 70], color=5))
    assert _values(calls) == [["text", "70", 56, 31, 15]]
    assert _curve(calls) == [["line", 82, 74, 113, 53, 5]]


def test_mock_graph_all_nan_draws_frame_and_dashes_at_128():
    calls = record(lambda s: s.graph([NAN, NAN, NAN], color=5))
    assert _values(calls) == [["text", "--", 56, 31, 15]]
    for line in FRAME_128:
        assert line in calls
    assert _curve(calls) == []


def test_mock_graph_one_point_draws_frame_and_value_at_128():
    calls = record(lambda s: s.graph([5], min_val=0, max_val=10, color=5))
    assert _values(calls) == [["text", "5", 60, 31, 15]]
    for line in FRAME_128:
        assert line in calls
    assert _curve(calls) == []


# NaN and infinity on the SSD1327 path (Arduino spec 5.11): no widget raises,
# value() and the integer labels write "--", bar and gauge stay empty, the
# compass has no needle.
INF = float("inf")


@pytest.mark.parametrize("bad", (NAN, INF, -INF), ids=("nan", "inf", "-inf"))
def test_mock_value_of_nan_or_infinity_draws_dashes_at_128(bad):
    calls = record(lambda s: s.value(bad, unit="C", label="Temp"))
    assert calls == record(lambda s: s.value("--", unit="C", label="Temp"))


def test_mock_gauge_labels_of_nan_and_infinity_are_dashes_at_128():
    calls = record(lambda s: s.gauge(50, min_val=NAN, max_val=INF, color=5))
    assert [c[1] for c in calls if c[0] == "text"] == ["--", "--"]
    # A NaN ratio leaves the gauge empty: no call in colour 5.
    assert not [c for c in calls if c[-1] == 5]


def test_mock_bar_and_gauge_of_nan_are_empty_at_128():
    assert record(lambda s: s.bar(NAN, color=5)) == record(lambda s: s.bar(0, color=5))
    assert record(lambda s: s.bar(-50, max_val=-100, color=5)) == record(
        lambda s: s.bar(0, color=5)
    )
    assert record(lambda s: s.gauge(NAN, color=5)) == record(lambda s: s.gauge(0, color=5))


@pytest.mark.parametrize("bad", (NAN, INF, -INF), ids=("nan", "inf", "-inf"))
def test_mock_compass_of_nan_or_infinity_has_no_needle_at_128(bad):
    calls = record(lambda s: s.compass(bad, color=5))
    assert calls
    assert not [c for c in calls if c[-1] == 5]


# value() centring on 128 (#351, Arduino placeValue: x = cx - tw / 2, with tw
# the real width of the text). draw_scaled_text is a true zoom, so a scale 2
# character is 16 px wide. With the test glyphs, '9' and '0' light their whole
# 8x8 cell, so the WHITE (15) ink box is the box of the text cells, and it is
# centred on the screen when x0 + x1 == 127 (pixels 0..127, centre 63.5).


def _ink_box(calls, color=15):
    rects = [c for c in calls if c[0] == "fill_rect" and c[5] == color]
    return (
        min(r[1] for r in rects),
        min(r[2] for r in rects),
        max(r[1] + r[3] - 1 for r in rects),
        max(r[2] + r[4] - 1 for r in rects),
    )


@pytest.mark.parametrize("val", (9, 900, 99.9))
def test_mock_value_is_centred_at_128(val):
    x0, _, x1, _ = _ink_box(record(lambda s: s.value(val)))
    assert x1 - x0 + 1 == len(str(val)) * 16
    assert x0 + x1 == 127


# compass() turns the whole rose by -heading (#436, Arduino compass(): "every
# element at angle a is drawn at a - h"): the needle and the N show north. At
# heading 90 the top of the screen points east, so the N is on the left and
# the E at the top. The 8x8 letter cells are those of Arduino kCompassCases.
@pytest.mark.parametrize(
    "heading,letters",
    (
        (0, {"N": (60, 3), "E": (117, 60), "S": (60, 117), "W": (3, 60)}),
        (90, {"N": (3, 60), "E": (60, 3), "S": (117, 60), "W": (60, 117)}),
        (180, {"N": (60, 117), "E": (3, 60), "S": (60, 3), "W": (117, 60)}),
        (270, {"N": (117, 60), "E": (60, 117), "S": (3, 60), "W": (60, 3)}),
        (45, {"N": (20, 20), "E": (100, 20), "S": (100, 100), "W": (20, 100)}),
    ),
)
def test_mock_compass_rose_turns_by_minus_heading_at_128(heading, letters):
    calls = record(lambda s: s.compass(heading))
    assert {c[1]: (c[2], c[3]) for c in calls if c[0] == "text"} == letters


def test_mock_face_default_is_the_idle_eyes_yellow():
    # face() draws by default in the yellow of the idle eyes (0xFFE0 on the
    # GC9A01, steami/_boot.py), (255, 255, 0): grey level 14 on the SSD1327.
    calls = record(lambda s: s.face("happy"))
    assert {c[-1] for c in calls} == {14}
    assert calls == record(lambda s: s.face("happy", color=(255, 255, 0)))
