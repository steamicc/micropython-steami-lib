"""The Jacdac module emulator on a simulated wire, against the real lib/jacdac client."""

import itertools
import json
import sys

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeWire,
    cleanup_jacdac,
    frame,
    load_jacdac,
    stm32_port,
)


class Rig:
    """The library Bus on side A, the emulator's EmulatorBus and loop on side B."""

    def __init__(self):
        self.clock = FakeClock()
        self.wire = FakeWire(self.clock)
        self.jd = load_jacdac(clock=self.clock)
        import jacdac_emulator as board  # after load_jacdac: it takes the patched clock
        from emulator_core import Emulator, LineReader

        self.jd._bus = self.jd.Bus(stm32_port(self.wire.uart_a, self.wire.tx_a))
        self.emulator = Emulator()
        self.bus = board.EmulatorBus(stm32_port(self.wire.uart_b, self.wire.tx_b), self.emulator)
        self.reader = LineReader()
        self.pending = []
        self.replies = []
        self.step = board.step
        # As on the board: the emulator counts its own ms from 0, the bus reads the raw ticks.
        self.clock.us += 7_000_000
        self.start = self.clock.ticks_ms()
        self.bus.last_rx = self.start
        self.wire.on_tick.append(self.on_tick)

    def now(self):
        return self.clock.ticks_ms() - self.start

    def on_tick(self):
        data = self.pending.pop(0) if self.pending else ""
        self.replies.extend(self.step(self.bus, self.emulator, self.reader, data, self.now()))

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


def test_streaming_asked_by_the_board_reaches_it(rig):
    ident = rig.plug("slider")
    rig.discover()
    bus = rig.jd._bus
    seen = []
    packet = bus._packet

    def spy(flags, device_id, service_index, command, payload):
        if not flags & 1 and command == 0x1101:
            seen.append(rig.now())
        packet(flags, device_id, service_index, command, payload)

    bus._packet = spy
    assert bus.set(bus.devices()[0], 1, 0x003, b"\x03")
    for _ in range(500):
        rig.clock.advance(1000)
        bus.poll()
    assert len(seen) == 3
    assert [b - a for a, b in itertools.pairwise(seen)] == pytest.approx([102, 102], abs=3)
    assert rig.cmd("state " + ident)["registers"]["1:003"] == "00"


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
    assert rig.cmd("hello")["protocol"] == 6


def test_exception_in_the_loop_does_not_escape(rig):
    def broken(now_ms):
        raise RuntimeError("due broke")

    rig.emulator.due = broken
    rig.clock.advance(5_000)
    assert any(not r.startswith(("OK ", "ERR ")) for r in rig.replies)


def _write_log(clock, bus_class, *extra):
    """The line log of one `_write` of a get frame by a bus of `bus_class`."""
    from tests.fake_machine.jacdac_line import FakeLine

    line = FakeLine(clock)  # the clock of load_jacdac(): its sleeps are logged on this line
    bus = bus_class(line.stm32_port(), *extra)
    bus._write(get_frame("ee01000000000001"))
    return line.log


def test_emulator_write_is_the_library_write_with_the_repl_interrupt_on(rig):
    """C1: the emulator sends a frame exactly as Bus._write does, as a background frame.

    The REPL UART has no FIFO: with every interrupt off for a frame, command characters were
    lost. A background frame keeps the interrupt of the REPL on, and no other.
    """
    import jacdac_emulator as board
    from emulator_core import Emulator

    library = _write_log(rig.clock, rig.jd.Bus)
    emulator = _write_log(rig.clock, board.EmulatorBus, Emulator())
    assert ("pause", 53, 0) in library and ("pause", 12, 0x3000) in library
    assert ("disable_irq",) in library  # the library keeps its cut (issue #784)
    assert ("irqs_off", -1, -33) in emulator  # every interrupt off but the one of its REPL
    irq = ("disable_irq", "enable_irq", "irqs_off", "irqs_on")
    assert [entry for entry in emulator if entry[0] not in irq] == [
        entry for entry in library if entry[0] not in irq
    ]


def test_idle_step_returns_the_shared_empty_value(rig):
    from emulator_core import NOTHING

    ident = rig.plug("keycap")
    rig.clock.advance(10_000)  # first announce out
    now = rig.now()
    assert rig.step(rig.bus, rig.emulator, rig.reader, "", now) is NOTHING
    assert rig.cmd("state " + ident)["plugged"] is True


def test_quiet_rule_defers_everything_for_2_ms_after_a_received_byte(rig):
    import jacdac_emulator as board

    ident = rig.plug("slider")
    rig.clock.advance(5_000)
    rig.wire.on_tick.remove(rig.on_tick)  # the test drives the loop turns itself
    rig.wire.log.clear()

    def sent():
        return [e[1] for e in rig.wire.log if e[0] == "write"]

    rig.wire.inject(get_frame(ident))  # a get from the board
    rig.clock.us += 100  # no tick: the loop has not run
    now = rig.now()
    rig.step(rig.bus, rig.emulator, rig.reader, "", now)  # reads the get, queues the answer
    assert sent() == [] and rig.emulator.answers  # a byte just came: nothing goes out
    rig.clock.us += (board.QUIET_MS - 1) * 1000
    rig.step(rig.bus, rig.emulator, rig.reader, "", rig.now())
    assert sent() == []
    rig.clock.us += 1000
    rig.step(rig.bus, rig.emulator, rig.reader, "", rig.now())
    assert len(sent()) == 1  # the answer, 2 ms after the last byte


def test_announce_is_deferred_while_the_line_is_busy(rig):
    import jacdac_emulator as board

    ident = rig.plug("keycap")
    rig.clock.advance(5_000)
    rig.wire.on_tick.remove(rig.on_tick)
    rig.wire.log.clear()
    rig.clock.us += 523_000  # next announce due
    rig.wire.inject(get_frame("0102030405060708"))  # traffic for another device
    rig.step(rig.bus, rig.emulator, rig.reader, "", rig.now())
    assert [e for e in rig.wire.log if e[0] == "write"] == []
    rig.clock.us += board.QUIET_MS * 1000
    rig.step(rig.bus, rig.emulator, rig.reader, "", rig.now())
    writes = [e[1] for e in rig.wire.log if e[0] == "write"]
    assert len(writes) == 1 and writes[0][4:12] == bytes.fromhex(ident)


def test_garbage_then_a_frame_split_across_two_reads_counts_one_bad_run(rig):
    ident = rig.plug("slider")
    good = get_frame(ident)
    scan(rig, bytes(range(7, 40)) + b"\x00" + good[:14])
    assert rig.emulator.bad_crcs == 0 and rig.emulator.gets == 0  # still arriving
    scan(rig, good[14:])
    assert rig.emulator.bad_crcs == 1  # the garbage, once
    assert rig.emulator.gets == 1


def test_read_char_maps_bytes_to_ascii(rig):
    import jacdac_emulator as board

    class Source:
        def __init__(self, data):
            self.data = data

        def read(self, n):
            data, self.data = self.data[:n], self.data[n:]
            return data

    bytes_in = Source(b"a\xff\n")
    assert [board._read_char(bytes_in) for _ in range(4)] == ["a", "?", "\n", ""]
    assert board._read_char(Source("z")) == "z"


def test_ready_uses_ipoll(rig):
    import jacdac_emulator as board

    class Poller:
        def __init__(self, ready):
            self.ready = ready

        def ipoll(self, timeout):
            assert timeout == 0
            return iter([(None, 1)] if self.ready else [])

    assert board._ready(Poller(True)) is True
    assert board._ready(Poller(False)) is False


def test_run_gives_the_core_a_clock_that_does_not_wrap(rig, monkeypatch):
    """M1: ticks_ms() wraps at 2**30 ms on the board; the core gets a monotonic count."""
    import types

    import jacdac_emulator as board

    period = 1 << 30
    # The board's ticks, wrapping: bus creation, start, then three loop turns.
    ticks = [period - 5, period - 4, period - 1, 3, 10]

    def ticks_ms():
        if not ticks:
            raise KeyboardInterrupt  # never loop forever
        return ticks.pop(0)

    def ticks_diff(a, b):
        return ((a - b + period // 2) & (period - 1)) - period // 2

    seen = []

    def step(bus, emulator, reader, data, now_ms):
        seen.append(now_ms)
        if len(seen) == 3:
            raise KeyboardInterrupt
        return ()

    class Poller:
        def register(self, *args):
            pass

        def ipoll(self, timeout):
            return iter(())

    monkeypatch.setattr(board, "ticks_ms", ticks_ms)
    monkeypatch.setattr(board, "ticks_diff", ticks_diff)
    monkeypatch.setattr(board, "step", step)
    monkeypatch.setitem(sys.modules, "select", types.SimpleNamespace(poll=Poller, POLLIN=1))
    monkeypatch.setattr(sys.modules["machine"], "mem32", {}, raising=False)
    board.run()
    assert seen == [3, 7, 14]
