"""The Jacdac module emulator on a simulated wire, against the real lib/jacdac client."""

import json

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeWire,
    cleanup_jacdac,
    frame,
    load_jacdac,
)


class Rig:
    """The library Bus on side A, the emulator's EmulatorBus and loop on side B."""

    def __init__(self):
        self.clock = FakeClock()
        self.wire = FakeWire(self.clock)
        self.jd = load_jacdac(clock=self.clock)
        import jacdac_emulator as board  # after load_jacdac: it takes the patched clock
        from emulator_core import Emulator, LineReader

        self.jd._bus = self.jd.Bus(self.wire.uart_a, self.wire.tx_a, lambda: True)
        self.emulator = Emulator()
        self.bus = board.EmulatorBus(self.wire.uart_b, self.wire.tx_b, lambda: True, self.emulator)
        self.reader = LineReader()
        self.pending = []
        self.replies = []
        self.step = board.step
        self.wire.on_tick.append(self.on_tick)

    def on_tick(self):
        data = self.pending.pop(0) if self.pending else ""
        now = self.clock.ticks_ms()
        self.replies.extend(self.step(self.bus, self.emulator, self.reader, data, now))

    def cmd(self, line, wait_ms=5):
        self.pending.append(line + "\n")
        self.replies.clear()
        self.clock.advance(wait_ms * 1000)
        assert self.replies, "no answer to " + line
        answer = self.replies[0]
        assert answer.startswith("OK "), answer
        return json.loads(answer[3:])

    def plug(self, kind):
        return self.cmd("plug " + kind)["id"]

    def discover(self):
        self.jd._bus.start()


@pytest.fixture
def rig():
    cleanup_jacdac()
    rig = Rig()
    yield rig
    cleanup_jacdac()


def test_library_discovers_emulated_modules(rig):
    ids = [rig.plug(kind) for kind in ("keycap", "rotary", "ring")]
    rig.discover()
    found = {d.id.hex(): d.services for d in rig.jd._bus.devices()}
    assert sorted(found) == sorted(ids)
    assert rig.jd.KeycapButton().is_connected()
    assert rig.jd.RotaryButton().is_connected()
    assert rig.jd.RgbRing().is_connected()


def test_get_and_set_round_trip(rig):
    ident = rig.plug("slider")
    ring_id = rig.plug("ring")
    rig.discover()
    slider = rig.jd.Slider()
    assert slider.is_connected()
    rig.cmd("level %s 50" % ident)
    assert slider.position() == pytest.approx(50, abs=0.5)
    ring = rig.jd.RgbRing()
    ring.fill((0, 0, 255))
    state = rig.cmd("state " + ring_id)
    writes = {(i, r): bytes.fromhex(v) for i, r, v in state["writes"]}
    assert writes[(1, 0x02)] == bytes([0, 0, 255] * 8)
    assert writes[(1, 0x01)] == bytes([26])


def test_click_is_counted(rig):
    ident = rig.plug("keycap")
    rig.discover()
    button = rig.jd.KeycapButton()
    assert button.is_connected()
    rig.cmd("click %s 3" % ident)
    rig.clock.advance(1_000_000)
    assert button.get_presses() == 3


def test_restart_is_seen(rig):
    ring_id = rig.plug("ring")
    rig.discover()
    ring = rig.jd.RgbRing()
    assert ring.is_connected()
    rig.clock.advance(2_000_000)  # restarts counter climbs
    rig.cmd("state " + ring_id)  # forget what the binding wrote
    rig.cmd("restart " + ring_id)
    rig.clock.advance(1_000_000)
    ring.num_pixels()
    writes = rig.cmd("state " + ring_id)["writes"]
    assert [1, 0x01, bytes([26]).hex()] in writes


def test_unplug_then_replug(rig):
    ident = rig.plug("keycap")
    rig.discover()
    button = rig.jd.KeycapButton()
    assert button.is_connected()
    rig.cmd("unplug " + ident)
    rig.clock.advance((rig.jd.GONE_MS + 300) * 1000)
    assert not button.is_connected()
    rig.cmd("replug " + ident)
    rig.clock.advance(1_000_000)
    assert button.is_connected()


def test_bad_frames_are_counted_and_skipped(rig):
    ident = rig.plug("slider")
    rig.discover()
    slider = rig.jd.Slider()
    assert slider.is_connected()
    rig.cmd("stats")
    good = frame(bytes.fromhex(ident), 0x01, 1, 0x1101)
    broken = bytearray(good)
    broken[0] ^= 0xFF
    for garbage in (bytes(range(7, 60)), bytes(broken)):
        rig.wire.inject(garbage)
        rig.clock.advance(5_000)
    assert rig.cmd("stats")["bad_crc"] >= 1
    assert abs(slider.position()) <= 1


def test_exception_in_a_command_keeps_the_loop(rig):
    def boom(args, now_ms):
        raise RuntimeError("boom")

    rig.emulator.cmd_boom = boom
    rig.pending.append("boom\n")
    rig.clock.advance(5_000)
    assert rig.replies and rig.replies[0].startswith("ERR ")
    assert rig.cmd("hello")["protocol"] == 1


def test_exception_in_the_loop_does_not_escape(rig):
    def broken(now_ms):
        raise RuntimeError("due broke")

    rig.emulator.due = broken
    rig.clock.advance(5_000)
    assert any(not r.startswith(("OK ", "ERR ")) for r in rig.replies)
