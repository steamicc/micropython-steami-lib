"""Mock tests of steami_screen.Screen.scroll(), the micro:bit display.scroll().

The display is a recording fake: on 128 px it draws through text(), on 240 px
through draw_glyphs(), as the real backends do.
"""

import sys
from itertools import pairwise

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

TEXT_COLOR = 7


class FakeDisplay:
    """Records fills, texts and shows, in order, in `events`."""

    def __init__(self, size):
        self.width = self.height = size
        self.events = []

    def fill_rect(self, x, y, w, h, c):
        self.events.append(("fill_rect", x, y, w, h, c))

    def text(self, s, x, y, c):
        self.events.append(("text", s, x, y, c))

    def show(self):
        self.events.append(("show",))

    def fill(self, c):
        self.events.append(("fill", c))


class FakeDisplay240(FakeDisplay):
    def draw_glyphs(self, fc, glyphs, n, bold, color):
        self.events.append(("glyphs", [(x, y) for _, x, y in glyphs], color))


@pytest.fixture
def mod(monkeypatch):
    load_driver_mock("steami_screen", None)
    device = sys.modules["steami_screen.device"]
    pauses = []
    monkeypatch.setattr(device, "sleep_ms", pauses.append)
    yield sys.modules["steami_screen"], pauses
    cleanup_driver("steami_screen")


def make(mod, size):
    steami_screen, pauses = mod
    display = (FakeDisplay if size == 128 else FakeDisplay240)(size)
    return steami_screen.Screen(display), display, pauses


def shows(display):
    return sum(1 for e in display.events if e[0] == "show")


def test_frames_and_step_128(mod):
    screen, display, _pauses = make(mod, 128)
    screen.scroll("abc")
    # 3 characters, 24 px: (128 + 24) / 2 px per frame
    assert shows(display) == 76
    texts = [e for e in display.events if e[0] == "text"]
    xs = [e[2] for e in texts]
    # the first frame holds the text at the right edge less one step
    assert xs[0] == 126
    # while the first character is on screen its x moves by one step per frame
    xa = [e[2] for e in texts if e[1].startswith("a")]
    assert len(xa) > 60
    assert all(b - a == -2 for a, b in pairwise(xa))
    # the middle rows of the screen
    assert {e[3] for e in texts} == {60}


def test_frames_and_step_240(mod):
    screen, display, pauses = make(mod, 240)
    screen.scroll("abc")
    # 24 px at 4 px per frame: (240 + 24) / 4
    assert shows(display) == 66
    assert len(pauses) == 66
    ys = {y for e in display.events if e[0] == "glyphs" for _, y in e[1]}
    assert ys == {112}


def test_empty_text_draws_nothing(mod):
    screen, display, pauses = make(mod, 128)
    screen.scroll("")
    assert display.events == []
    assert pauses == []


def test_returns_with_the_band_clear(mod):
    screen, display, _ = make(mod, 128)
    screen.scroll("Hi")
    assert display.events[-2:] == [("fill_rect", 0, 60, 128, 8, (0, 0, 0)), ("show",)]
    # no full-screen clear: the rest of the frame is kept
    assert not [e for e in display.events if e[0] == "fill"]


def test_only_visible_characters_are_drawn(mod):
    screen, display, _ = make(mod, 128)
    screen.scroll("x" * 40)
    for e in display.events:
        if e[0] == "text":
            _, s, x, _y, _c = e
            assert x + 8 * len(s) > 0 and x < 128
            assert len(s) <= 17


def test_accented_text_128(mod):
    screen, display, _ = make(mod, 128)
    screen.scroll("été")
    drawn = "".join(e[1] for e in display.events if e[0] == "text")
    assert "e" in drawn and "é" not in drawn  # folded to the base letter
    assert shows(display) == 76


def test_accented_text_240(mod):
    screen, display, _ = make(mod, 240)
    screen.scroll("été")
    assert shows(display) == 66
    assert [e for e in display.events if e[0] == "glyphs"]


def test_delay_is_honoured(mod):
    screen, display, pauses = make(mod, 128)
    screen.scroll("a", delay_ms=25)
    assert pauses == [25] * shows(display)
    pauses.clear()
    screen2, _display2, pauses2 = make(mod, 128)
    screen2.scroll("a")
    assert set(pauses2) == {80}


def test_colour_default_and_given(mod):
    steami_screen, _ = mod
    screen, display, _ = make(mod, 128)
    screen.scroll("a")
    assert {e[4] for e in display.events if e[0] == "text"} == {steami_screen.WHITE}
    screen, display, _ = make(mod, 128)
    screen.scroll("a", color=steami_screen.RED)
    assert {e[4] for e in display.events if e[0] == "text"} == {steami_screen.RED}
    screen, display, _ = make(mod, 240)
    screen.scroll("a", color=steami_screen.RED)
    assert {e[2] for e in display.events if e[0] == "glyphs"} == {steami_screen.RED}


def test_one_draw_call_per_frame(mod):
    # no per-frame buffer: each frame is one band clear, one text, one show
    screen, display, _ = make(mod, 128)
    screen.scroll("hello")
    kinds = [e[0] for e in display.events]
    assert kinds.count("fill_rect") == kinds.count("show")
    assert kinds.count("text") <= kinds.count("show")
