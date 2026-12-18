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


def scan(rig, *chunks):
    """Feed chunks to the EmulatorBus scanner, one scan each, with no clock movement."""
    rig.emulator.reset_stats()
    for chunk in chunks:
        rig.bus._rx.extend(chunk)
        rig.bus._scan()


def get_frame(ident, command=0x1101):
    return frame(bytes.fromhex(ident), 0x01, 1, command)


def test_healthy_traffic_counts_no_bad_frame(rig):
    ident = rig.plug("slider")
    good = get_frame(ident)
    scan(rig, b"\x00" + good + b"\x00" + good + b"\x00" + good + b"\x00", b"\x00" + good)
    assert rig.emulator.bad_crcs == 0
    assert rig.emulator.gets == 4


def test_corrupted_frame_is_counted_once_and_not_answered(rig):
    ident = rig.plug("slider")
    good = get_frame(ident)
    broken = bytearray(good)
    broken[8] ^= 0xFF
    scan(rig, b"\x00" + bytes(broken) + b"\x00")
    assert rig.emulator.bad_crcs == 0  # not judged before a good frame follows
    assert rig.emulator.gets == 0 and rig.emulator.answers == []
    scan(rig, b"\x00" + good)
    assert rig.emulator.bad_crcs == 1
    assert rig.emulator.gets == 1  # only the good frame


def test_garbage_is_counted_once_before_a_good_frame(rig):
    ident = rig.plug("slider")
    scan(rig, bytes(range(7, 60)))
    assert rig.emulator.bad_crcs == 0
    scan(rig, b"\x00" + get_frame(ident))
    assert rig.emulator.bad_crcs == 1


def test_partial_frame_is_not_counted_while_it_arrives(rig):
    ident = rig.plug("slider")
    good = get_frame(ident)
    scan(rig, b"\x00" + good[:14], good[14:] + b"\x00" + good)
    assert rig.emulator.bad_crcs == 0
    assert rig.emulator.gets == 2


def test_bad_frame_on_the_wire_does_not_stop_the_next_get(rig):
    ident = rig.plug("slider")
    rig.discover()
    slider = rig.jd.Slider()
    assert slider.is_connected()
    rig.emulator.reset_stats()
    broken = bytearray(get_frame(ident))
    broken[0] ^= 0xFF
    rig.wire.inject(bytes(broken))
    rig.clock.advance(5_000)
    assert rig.emulator.gets == 0 and rig.emulator.answers == []
    assert slider.position() == pytest.approx(0, abs=0.5)  # a real get, answered
    assert rig.emulator.bad_crcs == 1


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


def _write_log(clock, bus_class, *extra, complete_after=0):
    """The line log of one `_write` of a get frame by a bus of `bus_class`."""
    from tests.fake_machine.jacdac_line import FakeLine

    line = FakeLine(clock)  # the clock of load_jacdac(): its sleeps are logged on this line
    line.complete_after = complete_after
    bus = bus_class(line.uart, line.tx, line.tx_complete, *extra)
    bus._write(get_frame("ee01000000000001"))
    return line.log


@pytest.mark.parametrize("complete_after", [0, 3])
def test_emulator_write_is_the_library_write_without_the_interrupt_cut(rig, complete_after):
    """C1: the emulator sends a frame exactly as Bus._write does, but never cuts interrupts.

    The REPL UART has no FIFO: with interrupts off for a frame, command characters were lost.
    """
    import jacdac_emulator as board
    from emulator_core import Emulator

    library = _write_log(rig.clock, rig.jd.Bus, complete_after=complete_after)
    emulator = _write_log(rig.clock, board.EmulatorBus, Emulator(), complete_after=complete_after)
    assert ("sleep_us", 60) in library and ("sleep_us", 12) in library
    assert ("disable_irq",) in library  # the library keeps its cut (issue #784)
    irq = ("disable_irq", "enable_irq")
    assert emulator == [entry for entry in library if entry[0] not in irq]
