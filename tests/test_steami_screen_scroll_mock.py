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

    def show_rows(self, y, h):
        self.events.append(("rows", y, h))

    def fill(self, c):
        self.events.append(("fill", c))


class FullFlushDisplay(FakeDisplay):
    """A backend without show_rows(): scroll falls back to show()."""

    show_rows = None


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


@pytest.mark.parametrize("size", [128, 240])
def test_show_rows_sends_only_the_rows(mod, size):
    screen, display, _ = make(mod, size)
    screen.show_rows(100, 20)
    assert display.events == [("rows", 100, 20)]


def test_show_rows_sends_the_frame_without_partial_flush(mod):
    steami_screen, _ = mod
    display = FullFlushDisplay(128)
    steami_screen.Screen(display).show_rows(100, 20)
    assert display.events == [("show",)]


def shows(display):
    """Frames flushed: partial flushes, plus full ones."""
    return sum(1 for e in display.events if e[0] in ("show", "rows"))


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
    # 24 px at 2 px per frame: (240 + 24) / 2, the same step as on 128 px
    assert shows(display) == 132
    assert len(pauses) == 131  # no pause after the last frame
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
    assert display.events[-2:] == [("fill_rect", 0, 60, 128, 8, (0, 0, 0)), ("rows", 60, 8)]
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
    assert shows(display) == 132
    assert [e for e in display.events if e[0] == "glyphs"]


def test_delay_is_honoured(mod):
    screen, display, pauses = make(mod, 128)
    screen.scroll("a", delay_ms=25)
    assert pauses == [25] * (shows(display) - 1)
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
    assert kinds.count("fill_rect") == kinds.count("rows")
    assert kinds.count("text") <= kinds.count("rows")


def test_flush_is_the_band_rows_only(mod):
    for size, y, h in ((128, 60, 8), (240, 112, 16)):
        screen, display, _ = make(mod, size)
        screen.scroll("ab")
        assert not [e for e in display.events if e[0] == "show"]
        flushes = [e for e in display.events if e[0] == "rows"]
        assert flushes and set(flushes) == {("rows", y, h)}


def test_full_flush_when_the_backend_has_no_partial_one(mod):
    steami_screen, _pauses = mod
    display = FullFlushDisplay(128)
    steami_screen.Screen(display).scroll("ab")
    assert not [e for e in display.events if e[0] == "rows"]
    assert shows(display) == 72


def test_no_pause_after_the_last_frame(mod):
    screen, display, pauses = make(mod, 128)
    screen.scroll("ab")
    assert len(pauses) == shows(display) - 1
    assert display.events[-1][0] == "rows"  # flushed, then returned at once


def test_only_visible_glyphs_are_drawn_240(mod):
    screen, display, _ = make(mod, 240)
    screen.scroll("x" * 60)
    drawn = [e for e in display.events if e[0] == "glyphs"]
    assert drawn
    for _, xy, _c in drawn:
        assert len(xy) <= 31
        assert xy[0][0] + 8 * len(xy) > 0 and xy[-1][0] < 240


def test_ssd1327_show_rows_sends_the_rows_of_the_buffer():
    load_driver_mock("ssd1327", None)
    try:
        module = sys.modules["ssd1327.device"]
        cmds, data = [], []

        class Raw(module.SSD1327):
            def __init__(self):
                self.width = self.height = 128
                self.buffer = bytearray(range(256)) * 32
                self.col_addr, self.row_addr = (0, 63), (0, 127)

            def write_cmd(self, cmd):
                cmds.append(cmd)

            def write_data(self, buf):
                data.append(bytes(buf))

        raw = Raw()
        raw.show_rows(60, 8)
        assert cmds[-1] == 67  # row end 67, row start 60 before it
        assert cmds[-2] == 60
        assert data == [bytes(raw.buffer[60 * 64 : 68 * 64])]
        data.clear()
        raw.show_rows(124, 10)  # clipped to the panel
        assert cmds[-1] == 127 and len(data[0]) == 4 * 64
    finally:
        cleanup_driver("ssd1327")


# ----- the exact panel objects of each release -----


@pytest.fixture
def boards(monkeypatch):
    """new(release) -> (Screen, raw, spi) built as Steami._build_display does."""
    for name in ("steami_screen", "ssd1327", "gc9a01"):
        load_driver_mock(name, None)
    monkeypatch.setattr(sys.modules["steami_screen.device"], "sleep_ms", lambda ms: None)
    monkeypatch.setattr(sys.modules["ssd1327.device"], "sleep_us", lambda us: None, raising=False)
    from tests.fake_machine import FakePin, FakeSPI

    def new(release):
        steami_screen = sys.modules["steami_screen"]
        spi = FakeSPI(1)
        dc, cs, rst = FakePin("dc"), FakePin("cs"), FakePin("rst")
        if release == "V1c":
            raw = sys.modules["gc9a01"].GC9A01(spi, dc, cs, rst)
            raw.init()
            display = steami_screen.GC9A01Display(raw)
        else:  # V1a and V1b: the same panel object
            raw = sys.modules["ssd1327"].WS_OLED_128X128_SPI(spi, dc, rst, cs)
            display = steami_screen.SSD1327Display(raw)
        spi.clear()
        return steami_screen.Screen(display), raw, spi

    yield new
    for name in ("steami_screen", "ssd1327", "gc9a01"):
        cleanup_driver(name)


@pytest.mark.parametrize("release", ["V1a", "V1b", "V1c"])
def test_scroll_on_the_panel_object_of_each_release(boards, release):
    screen, raw, spi = boards(release)
    assert hasattr(raw, "show_rows")
    screen.scroll("ab")
    assert spi.writes  # the band reached the bus
    # far fewer bytes than one full frame per step: only the band rows
    full = 128 * 64 if release != "V1c" else 240 * 240 * 2
    sent = sum(len(d) for _dc, _cs, d in spi.writes)
    frames = (screen.width + 16 + 1) // 2
    assert sent < frames * full // 6


@pytest.mark.parametrize("release", ["V1a", "V1b", "V1c"])
def test_wrapper_falls_back_to_show_when_the_panel_has_no_show_rows(boards, release):
    screen, raw, _spi = boards(release)
    shown = []

    class OldPanel:
        """The panel object without show_rows(), as an older driver."""

        def __getattr__(self, name):
            if name == "show_rows":
                raise AttributeError(name)
            return getattr(raw, name)

        def show(self):
            shown.append(1)

    wrapper = type(screen._d)(OldPanel())
    steami_screen = sys.modules["steami_screen"]
    steami_screen.Screen(wrapper).scroll("a")
    assert len(shown) == (wrapper.width + 8 + 1) // 2
