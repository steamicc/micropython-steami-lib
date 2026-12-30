"""Mock tests of the RGB Strip module."""

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

LED_STRIP = 0x126F00E0
LED = 0x1609D4F0
POWER = 0x1FA4C95A
RUN = 0x81


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _strip(length=15, **kwargs):
    registers = {0x81: length.to_bytes(2, "little"), 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    return FakeJacdacDevice("b2b2c3d4e5f60718", [LED_STRIP], registers, **kwargs)


@pytest.fixture(autouse=True)
def power(line):
    line.plug(FakeJacdacDevice("e1b2c3d4e5f60718", [POWER]))  # no J05 hint


def _program(colors):
    """setall with one colour per pixel, then show without a wait."""
    return b"\xd0\xc0" + bytes((len(colors) // 3,)) + bytes(colors) + b"\xd5\x00"


def test_binding_writes_safe_defaults_mock(jd, line):
    fake = _strip()
    line.plug(fake)
    assert jd.RgbStrip().num_pixels() == 15
    assert (1, 0x01, bytes([26])) in fake.writes
    assert (1, 0x07, b"\x3c\x00") in fake.writes
    assert [w for w in fake.writes if w[1] == 0x81] == []  # length left as it is


def test_fill_and_clear_mock(jd, line):
    fake = _strip(3)
    line.plug(fake)
    strip = jd.RgbStrip()
    strip.fill((1, 2, 3))
    strip.clear()
    assert fake.commands == [(1, RUN, _program([1, 2, 3] * 3)), (1, RUN, _program([0] * 9))]


def test_set_pixel_waits_for_show_mock(jd, line):
    fake = _strip(3)
    line.plug(fake)
    strip = jd.RgbStrip()
    strip.set_pixel(1, (255, 0, 0))
    assert fake.commands == []
    strip.show()
    assert fake.commands == [(1, RUN, _program([0, 0, 0, 255, 0, 0, 0, 0, 0]))]


def test_length_is_written_mock(jd, line):
    fake = _strip(15)
    line.plug(fake)
    strip = jd.RgbStrip(length=30)
    assert strip.num_pixels() == 30
    assert (1, 0x81, b"\x1e\x00") in fake.writes
    strip.fill((0, 0, 9))
    assert fake.commands[-1] == (1, RUN, _program([0, 0, 9] * 30))


def test_same_length_is_not_written_mock(jd, line):
    fake = _strip(30)
    line.plug(fake)
    jd.RgbStrip(length=30).num_pixels()
    assert [w for w in fake.writes if w[1] == 0x81] == []


def test_a_long_strip_fits_in_one_frame_mock(jd, line):
    fake = _strip(300)
    line.plug(fake)
    strip = jd.RgbStrip()
    assert strip.num_pixels() == 75
    strip.fill((9, 9, 9))
    assert len(fake.commands[-1][2]) <= 236


@pytest.mark.parametrize(("length", "kept"), [(300, 75), (0, 1), (-3, 1)])
def test_length_is_clamped_mock(jd, line, length, kept):
    line.plug(_strip())
    assert jd.RgbStrip(length=length).num_pixels() == kept


def test_budget_is_shared_with_a_ring_mock(jd, line):
    fake = _strip()
    ring = FakeJacdacDevice("943aa9036cc36b98", [LED], {0x182: b"\x08\x00"})
    line.plug(fake)
    line.plug(ring)
    strip = jd.RgbStrip()
    strip.num_pixels()
    jd.RgbRing().num_pixels()
    strip.num_pixels()
    assert fake.writes[-1] == (1, 0x07, (30).to_bytes(2, "little"))
    assert (1, 0x07, (30).to_bytes(2, "little")) in ring.writes


def test_missing_strip_mock(jd, capsys):
    strip = jd.RgbStrip()
    strip.fill((1, 2, 3))
    assert strip.num_pixels() == 0
    out = capsys.readouterr().out
    assert out.startswith("[STeaMi] RGB strip: not on the Jacdac bus")
    assert out.count("(J01)\n") == 1


def test_a_longer_length_left_in_the_module_is_shortened_mock(jd, line):
    fake = _strip(150)
    line.plug(fake)
    assert jd.RgbStrip(length=75).num_pixels() == 75
    assert (1, 0x81, b"\x4b\x00") in fake.writes


def test_restart_runs_the_image_again_mock(jd, line):
    # Issue #940: the program of the image is a command, sent again after the settings.
    fake = _strip(3, restarts=5)
    line.plug(fake)
    strip = jd.RgbStrip(length=3)
    strip.fill((1, 2, 3))
    strip.set_pixel(0, (9, 9, 9))  # not shown
    fake.writes.clear()
    fake.commands.clear()
    seen = []
    fake.commands = _Watched(seen, fake.writes)
    fake.restarts = 1
    line.announce_all()
    assert strip.num_pixels() == 3
    assert fake.commands == [(1, RUN, _program([1, 2, 3] * 3))]
    assert (1, 0x07, b"\x3c\x00") in seen[0]  # the cap was written before the image
    strip.num_pixels()
    assert len(fake.commands) == 1


class _Watched(list):
    """A list of commands that notes the writes already there at each one."""

    def __init__(self, seen, writes):
        super().__init__()
        self._seen = seen
        self._writes = writes

    def append(self, item):
        self._seen.append(list(self._writes))
        super().append(item)


def test_release_forgets_the_image_of_a_strip_mock(jd, line):
    fake = _strip(3, restarts=5)
    line.plug(fake)
    strip = jd.RgbStrip()
    strip.fill((1, 2, 3))
    strip.release()
    fake.commands.clear()
    fake.restarts = 1
    line.announce_all()
    strip.num_pixels()
    assert fake.commands == []


class _DeafToLength(FakeJacdacDevice):
    """A strip that drops the writes of its length while `deaf`."""

    deaf = False

    def handle(self, data):
        if self.deaf and data[14] | data[15] << 8 == 0x2081:
            return []
        return super().handle(data)


def test_unacked_length_after_a_restart_is_written_again_mock(jd, line):
    registers = {0x81: b"\x03\x00", 0x01: b"\x0f", 0x07: b"\xc8\x00"}
    fake = _DeafToLength("b2b2c3d4e5f60718", [LED_STRIP], registers, restarts=5)
    line.plug(fake)
    strip = jd.RgbStrip(length=3)
    strip.fill((1, 2, 3))
    fake.restarts = 1
    fake.registers[(1, 0x81)] = b"\x0f\x00"  # back from its restart with its own length
    fake.deaf = True
    line.announce_all()
    strip.num_pixels()
    fake.deaf = False
    fake.commands.clear()
    assert strip.num_pixels() == 3  # not left configured at 15 without its image
    assert fake.commands == [(1, RUN, _program([1, 2, 3] * 3))]
