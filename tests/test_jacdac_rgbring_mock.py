"""Mock tests of the RGB Ring module."""

import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeJacdacDevice,
    FakeLine,
    cleanup_jacdac,
    load_jacdac,
)

LED = 0x1609D4F0
RELAY = 0x183FE656
SERVO = 0x12FC9103
NAN = float("nan")


@pytest.fixture
def line():
    return FakeLine(FakeClock())


@pytest.fixture
def jd(line):
    module = load_jacdac(clock=line.clock)
    module._bus = module.Bus(line.stm32_port())
    yield module
    cleanup_jacdac()


def _ring(id_hex="943aa9036cc36b98", **kwargs):
    return FakeJacdacDevice(id_hex, [LED], {0x182: b"\x08\x00"}, **kwargs)


def _pixels(fake):
    return [payload for index, reg, payload in fake.writes if (index, reg) == (1, 0x02)]


def test_lazy_loading_mock(jd):
    assert "jacdac_rgbring" not in sys.modules
    assert jd.RgbRing.__name__ == "RgbRing"
    assert "jacdac_rgbring" in sys.modules


def test_binding_writes_safe_defaults_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    assert jd.RgbRing().num_pixels() == 8
    assert (1, 0x01, bytes([26])) in fake.writes
    assert (1, 0x07, (60).to_bytes(2, "little")) in fake.writes


def test_fill_and_clear_are_immediate_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    assert _pixels(fake) == [bytes([0, 0, 255] * 8)]
    ring.clear()
    assert _pixels(fake)[-1] == bytes(24)


def test_set_pixel_waits_for_show_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((1, 2, 3))
    ring.set_pixel(0, (255, 0, 0))
    ring.set_pixel(7, (0, 255, 0))
    ring.set_pixel(3, (0, 0, 255))
    assert len(_pixels(fake)) == 1
    ring.show()
    expected = [1, 2, 3] * 8
    expected[0:3] = [255, 0, 0]
    expected[21:24] = [0, 255, 0]
    expected[9:12] = [0, 0, 255]
    assert _pixels(fake)[-1] == bytes(expected)


def test_nan_arguments_are_ignored_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.num_pixels()
    before = list(fake.writes)
    ring.fill((0, 0, NAN))
    ring.set_pixel(1, (NAN, 0, 0))
    ring.set_brightness(NAN)
    ring.show()
    assert _pixels(fake) == [bytes(24)]  # show() sent the untouched buffer
    assert [w for w in fake.writes if w not in before and w[1] != 0x02] == []


def test_values_are_clamped_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((-5, 300, 127.6))
    assert _pixels(fake)[-1] == bytes([0, 255, 128] * 8)
    ring.set_brightness(150)
    assert fake.writes[-1] == (1, 0x01, bytes([255]))
    ring.set_brightness(-1)
    assert fake.writes[-1] == (1, 0x01, bytes([0]))
    ring.set_pixel(99, (1, 1, 1))
    ring.set_pixel(-1, (1, 1, 1))
    ring.show()
    assert _pixels(fake)[-1] == bytes([0, 255, 128] * 8)


def test_budget_is_shared_mock(jd, line):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    line.plug(b)
    ring_a, ring_b = jd.RgbRing(0), jd.RgbRing(1)
    ring_a.num_pixels()
    ring_b.num_pixels()
    half = (1, 0x07, (30).to_bytes(2, "little"))
    assert a.writes[-1] == half
    assert b.writes[-1] == half
    line.unplug(b)
    line.clock.advance(2_001_000)
    ring_a.clear()
    assert (1, 0x07, (60).to_bytes(2, "little")) in a.writes[-2:]


def _caps(fake):
    return [payload[0] for index, reg, payload in fake.writes if (index, reg) == (1, 0x07)]


def test_two_objects_of_one_ring_get_the_whole_budget_mock(jd, line):
    # Issue #929: the budget is shared between modules, not between objects.
    a = _ring("aa00000000000001")
    line.plug(a)
    first, second = jd.RgbRing(), jd.RgbRing()
    first.num_pixels()
    second.num_pixels()
    first.clear()
    assert set(_caps(a)) == {60}
    b = _ring("bb00000000000002")
    line.plug(b)
    jd.RgbRing(1).num_pixels()
    first.clear()
    second.clear()
    assert _caps(a)[-2:] == [60, 30]  # written once for the module, not once per object
    assert _caps(b) == [30]


def test_rings_made_again_and_again_are_not_kept_mock(jd, line):
    # Issue #929: nothing tells that an object is dropped; the share ended at 0 mA.
    fake = _ring()
    line.plug(fake)
    for _ in range(100):
        jd.RgbRing().fill((0, 0, 255))
    assert set(_caps(fake)) == {60}
    assert len(sys.modules["jacdac_rgbring"]._rings) == 1


def test_a_ring_left_by_its_object_takes_no_share_mock(jd, line):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    line.plug(b)
    ring = jd.RgbRing()
    ring.num_pixels()
    line.unplug(a)
    line.clock.advance(2_001_000)
    ring.clear()  # the object goes to the other ring
    line.plug(a)
    ring.clear()
    assert ring.device_id() == "bb00000000000002"
    assert set(_caps(b)) == {60}
    assert len(sys.modules["jacdac_rgbring"]._rings) == 1


def test_a_ring_that_changed_kind_takes_no_share_mock(jd, line):
    # Issue #879: still on the bus, but with another firmware, it kept its part.
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002", restarts=5)
    line.plug(a)
    line.plug(b)
    ring_a, ring_b = jd.RgbRing(0), jd.RgbRing(1)
    ring_a.num_pixels()
    ring_b.num_pixels()
    assert _caps(a)[-1] == 30
    b.services, b.restarts = (RELAY,), 1
    line.announce_all()
    ring_a.clear()
    assert _caps(a)[-1] == 60


def test_a_ring_that_changed_kind_leaves_the_state_of_its_new_kind_mock(jd, line):
    # What the bus keeps for the servo must not go with the ring that was there.
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002", restarts=5)
    line.plug(a)
    line.plug(b)
    ring_a, ring_b = jd.RgbRing(0), jd.RgbRing(1)
    ring_a.num_pixels()
    ring_b.num_pixels()
    b.services, b.restarts = (SERVO,), 1
    line.announce_all()
    jd.Servo().set_angle(90)
    kept = list(jd._bus._plays[b.id, 1])
    ring_a.clear()  # shares the budget again
    ring_b.clear()  # looks for a ring
    assert jd._bus._plays[b.id, 1] == kept


def test_missing_ring_does_nothing_mock(jd, line, capsys):
    ring = jd.RgbRing()
    ring.fill((255, 0, 0))
    ring.set_pixel(0, (255, 0, 0))
    ring.show()
    ring.set_brightness(50)
    assert ring.num_pixels() == 0
    assert capsys.readouterr().out == "[STeaMi] RGB ring: not on the Jacdac bus (J01)\n"
    assert [e for e in line.log if e[0] == "write"] == []


def test_restart_rewrites_settings_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_brightness(50)
    fake.writes.clear()
    fake.restarts = 1
    line.announce_all()
    ring.num_pixels()
    assert (1, 0x01, bytes([128])) in fake.writes
    assert (1, 0x07, (60).to_bytes(2, "little")) in fake.writes


def test_restart_seen_while_idle_rewrites_settings_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_brightness(50)
    fake.writes.clear()
    fake.restarts = 1  # a reset, then the counter climbs back while the program waits
    line.announce_all()
    fake.restarts = 5
    line.clock.advance(3_000_000)
    ring.fill((255, 255, 255))
    assert (1, 0x01, bytes([128])) in fake.writes
    assert (1, 0x07, (60).to_bytes(2, "little")) in fake.writes


def test_unanswered_pixel_count_is_asked_again_mock(jd, line):
    fake = _ring()
    fake.silent = True
    line.plug(fake)
    ring = jd.RgbRing()
    assert ring.num_pixels() == 0
    fake.silent = False
    ring.fill((0, 0, 255))
    assert _pixels(fake)[-1] == bytes([0, 0, 255] * 8)


def test_unacked_settings_are_written_again_mock(jd, line):
    fake = _ring(acks=False)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.num_pixels()
    fake.acks = True
    fake.writes.clear()
    ring.clear()
    assert (1, 0x01, bytes([26])) in fake.writes
    assert (1, 0x07, (60).to_bytes(2, "little")) in fake.writes


def test_float_index_and_infinite_values_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_pixel(2.7, (1, 1, 1))
    ring.show()
    assert _pixels(fake)[-1][6:9] == bytes([1, 1, 1])
    ring.fill((float("inf"), 0, 0))
    ring.set_pixel(float("inf"), (1, 1, 1))
    ring.set_brightness(float("-inf"))
    assert len(_pixels(fake)) == 1


def test_wrong_colour_shape_is_ignored_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_pixel(0, (1, 2))
    ring.set_pixel(0, (1, 2, 3, 4))
    ring.fill((1, 2))
    ring.show()
    assert _pixels(fake) == [bytes(24)]


def _restart(line, fake):
    fake.restarts = 5  # a real restart each time: the counter climbs, then falls
    line.announce_all()
    fake.writes.clear()
    fake.restarts = 1
    line.announce_all()


def test_restart_shows_the_image_again_mock(jd, line):
    # Issue #940: a ring that restarts is dark; the image goes back at the next call.
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_brightness(50)
    ring.fill((0, 0, 255))
    _restart(line, fake)
    assert ring.num_pixels() == 8
    assert fake.writes == [  # the cap before the pixels: never lit without it
        (1, 0x01, bytes([128])),
        (1, 0x07, (60).to_bytes(2, "little")),
        (1, 0x02, bytes([0, 0, 255] * 8)),
    ]
    ring.num_pixels()
    assert len(_pixels(fake)) == 1  # once per restart


def test_restart_shows_what_was_shown_not_the_buffer_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((1, 2, 3))
    ring.set_pixel(0, (255, 0, 0))  # not sent: show() was not called
    _restart(line, fake)
    ring.num_pixels()
    assert _pixels(fake) == [bytes([1, 2, 3] * 8)]
    ring.show()  # the buffer is kept
    assert _pixels(fake)[-1] == bytes([255, 0, 0] + [1, 2, 3] * 7)


def test_restart_shows_nothing_before_a_first_image_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.set_pixel(0, (255, 0, 0))
    _restart(line, fake)
    ring.num_pixels()
    assert _pixels(fake) == []


def test_a_new_image_after_a_restart_is_sent_alone_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    ring.fill((255, 0, 0))  # no flash of the old image first
    assert _pixels(fake) == [bytes([255, 0, 0] * 8)]
    ring.set_pixel(0, (0, 255, 0))
    _restart(line, fake)
    ring.show()  # the same for show() as the first call
    assert _pixels(fake) == [bytes([0, 255, 0] + [255, 0, 0] * 7)]


def test_set_pixel_after_a_restart_shows_the_old_image_first_mock(jd, line):
    # Accepted: set_pixel() as the first call replays, then show() sends the new image.
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((255, 0, 0))
    _restart(line, fake)
    ring.set_pixel(0, (0, 255, 0))
    assert _pixels(fake) == [bytes([255, 0, 0] * 8)]
    ring.show()
    assert _pixels(fake) == [bytes([255, 0, 0] * 8), bytes([0, 255, 0] + [255, 0, 0] * 7)]


def test_a_new_image_asked_without_the_module_forgets_the_old_one_mock(jd, line):
    fake = _ring()
    line.plug(fake)
    for ask in ("fill", "show"):
        ring = jd.RgbRing()
        ring.fill((0, 0, 255))
        line.unplug(fake)
        line.clock.advance(2_001_000)
        if ask == "fill":
            ring.fill((255, 0, 0))  # lost: no module
        else:
            ring.show()
        fake.writes.clear()
        line.plug(fake)
        assert ring.num_pixels() == 8
        assert _pixels(fake) == []  # nothing stale comes back
        ring.release()


def test_image_waits_for_the_power_cap_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.acks = False
    ring.num_pixels()
    assert _pixels(fake) == []  # the cap is not acknowledged: no pixels yet
    fake.acks = True
    fake.writes.clear()
    ring.num_pixels()
    assert fake.writes[-1] == (1, 0x02, bytes([0, 0, 255] * 8))
    assert fake.writes.index((1, 0x07, (60).to_bytes(2, "little"))) < len(fake.writes) - 1


class _Deaf(FakeJacdacDevice):
    """A ring that takes the writes of one register without the acknowledgement asked."""

    deaf = 0  # the register, 0 for none

    def handle(self, data):
        out = super().handle(data)
        return [] if self.deaf and data[14] | data[15] << 8 == 0x2000 | self.deaf else out


def _deaf_ring():
    return _Deaf("943aa9036cc36b98", [LED], {0x182: b"\x08\x00"}, restarts=5)


def test_image_waits_for_an_acknowledged_power_cap_mock(jd, line):
    fake = _deaf_ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.deaf = 0x07  # the brightness is acknowledged, the cap alone is not
    ring.num_pixels()
    assert (1, 0x01, bytes([26])) in fake.writes
    assert _pixels(fake) == []
    fake.deaf = 0
    ring.num_pixels()
    assert _pixels(fake) == [bytes([0, 0, 255] * 8)]


def test_unacked_image_is_sent_again_mock(jd, line):
    fake = _deaf_ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.deaf = 0x02
    ring.num_pixels()
    fake.deaf = 0
    fake.writes.clear()
    ring.num_pixels()
    assert _pixels(fake) == [bytes([0, 0, 255] * 8)]
    ring.num_pixels()
    assert len(_pixels(fake)) == 1


def test_unacked_new_image_after_a_restart_is_sent_again_mock(jd, line):
    fake = _deaf_ring()
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    _restart(line, fake)
    fake.deaf = 0x02
    ring.fill((255, 0, 0))  # the ring just restarted does not acknowledge it
    fake.deaf = 0
    fake.writes.clear()
    ring.num_pixels()
    assert _pixels(fake) == [bytes([255, 0, 0] * 8)]  # not left dark and configured
    ring.num_pixels()
    assert len(_pixels(fake)) == 1


def test_release_forgets_the_image_mock(jd, line):
    fake = _ring(restarts=5)
    line.plug(fake)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    ring.release()
    _restart(line, fake)
    ring.num_pixels()  # the same object, bound again
    jd.RgbRing().num_pixels()  # and a new one
    assert _pixels(fake) == []


def test_image_follows_the_object_to_another_ring_mock(jd, line):
    a, b = _ring("aa00000000000001"), _ring("bb00000000000002")
    line.plug(a)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.unplug(a)
    line.clock.advance(2_001_000)
    ring.num_pixels()
    line.plug(b)
    assert ring.num_pixels() == 8
    assert _pixels(b) == [bytes([0, 0, 255] * 8)]


def test_image_of_another_size_is_not_sent_mock(jd, line):
    a = _ring("aa00000000000001")
    b = FakeJacdacDevice("bb00000000000002", [LED], {0x182: b"\x0c\x00"})
    line.plug(a)
    ring = jd.RgbRing()
    ring.fill((0, 0, 255))
    line.unplug(a)
    line.clock.advance(2_001_000)
    ring.num_pixels()
    line.plug(b)
    assert ring.num_pixels() == 12
    assert _pixels(b) == []


@pytest.mark.parametrize("count", [64, 65, 79, 100, 300])
def test_a_long_ring_uses_its_first_64_leds_mock(jd, line, count):
    # Issue #977: from 79 LEDs the image passed the 240 bytes of a frame, from 84 it raised.
    fake = FakeJacdacDevice("943aa9036cc36b98", [LED], {0x182: count.to_bytes(2, "little")})
    line.plug(fake)
    ring = jd.RgbRing()
    assert ring.num_pixels() == 64
    ring.fill((0, 0, 255))
    assert _pixels(fake) == [bytes([0, 0, 255] * 64)]
