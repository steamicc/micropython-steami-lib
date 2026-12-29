"""Host rehearsal of the restart scenarios of tests/test_jacdac_emulated_hardware.py.

No board needed: the scenario functions themselves run here. The real PC client talks to the
real emulator core, the board script runs against the real lib/jacdac, and the two are joined
by the simulated wire of tests/test_jacdac_emulator_wire_mock.py, with the background task of
the library run every 50 ms on the fake clock. So what the bench should show is known before
anybody plugs a board. The three faults: a press told before the announce of a restart
(micropython-steami-lib#984), a second restart that announces the same counter (#985), a zero
given for the reading of a sensor that has just restarted (#986).

Played with lib/jacdac of an older commit, they fail as the docstrings of the scenarios say:
all six before #984, four at #984 (the two presses pass), the Moisture Sensor at #985 (announced
late, and here with the same counter too: a reading asked between the restart and the read of
its announce, which is a matter of timing).

One clock here: while the PC side waits or talks to the emulator, the board script stands
still (its background task runs). On the bench the two run side by side.
"""

import builtins
import json
import types

import pytest

from tests import test_jacdac_emulated_hardware as suite
from tests.fake_machine.jacdac_line import cleanup_jacdac
from tests.runner.jacdac_emulator import EmulatorError, JacdacEmulator
from tests.test_jacdac_emulator_wire_mock import Rig

TICK_MS = 50


class BoardRig(Rig):
    """The rig of the wire tests, with a tested board that starts at its first script."""

    def __init__(self):
        super().__init__()
        self.background = None

    def boot(self):
        """What the first `jacdac.get_bus()` of a script does, once: nothing heard before."""
        if self.background is None:
            bus = self.jd._bus
            self.wire.uart_a.read()
            callbacks = []
            bus._port.background = lambda callback, period_ms: callbacks.append(callback) or True
            bus.start()
            self.jd._start_background(bus)
            self.background = callbacks[0]
            self.next_tick = self.clock.ticks_ms() + TICK_MS
            self.wire.on_tick.append(self.board_tick)

    def board_tick(self):
        now = self.clock.ticks_ms()
        if now >= self.next_tick:
            self.next_tick = now + TICK_MS
            self.background()

    def wait(self, ms):
        self.clock.advance(int(ms * 1000))


class HostSerial:
    """The serial port of the emulator board: one ms of the bench goes by at each look."""

    def __init__(self, rig):
        self.rig = rig
        self.incoming = b""
        self.latency_ms = 0  # of a line, each way: 10 to 50 ms for a command on the bench

    def write(self, data):
        self.rig.wait(self.latency_ms)
        self.rig.pending.append(data.decode())
        self.rig.wait(self.latency_ms)

    def inWaiting(self):  # noqa: N802  (the name mpremote's transport gives it)
        self.rig.wait(1)
        for line in self.rig.replies:
            self.incoming += line.encode() + b"\r\n"
        self.rig.replies.clear()
        return len(self.incoming)

    def read(self, n):
        data, self.incoming = self.incoming[:n], self.incoming[n:]
        return data


class HostBoard:
    """Stands in for JacdacBoard.stream: runs the board script here, on the fake clock."""

    def __init__(self, rig):
        self.rig = rig

    def stream(self, script, on_line):
        rig = self.rig
        rig.boot()

        def fake_import(name, *args, **kwargs):
            if name == "jacdac":
                return rig.jd
            if name == "time":
                return types.SimpleNamespace(sleep_ms=rig.wait)
            return __import__(name, *args, **kwargs)

        def fake_print(*words):
            on_line(" ".join(str(word) for word in words))

        scope = {"__builtins__": dict(vars(builtins), __import__=fake_import, print=fake_print)}
        exec(compile(script, "<board script>", "exec"), scope)  # noqa: S102
        return json.loads(json.dumps(scope["result"]))  # as it comes back from a board


@pytest.fixture
def bench(monkeypatch):
    """(emu, bridge): the two fixtures of the hardware suite, on the PC."""
    cleanup_jacdac()
    rig = BoardRig()
    emu = JacdacEmulator("no port")
    emu._transport = types.SimpleNamespace(serial=HostSerial(rig))
    clock = types.SimpleNamespace(
        monotonic=lambda: rig.clock.us / 1e6, sleep=lambda s: rig.wait(s * 1000)
    )
    monkeypatch.setattr(suite, "time", clock)
    yield emu, HostBoard(rig)
    cleanup_jacdac()


def play(scenario, bench, *args):
    """Run a scenario of the hardware suite; here the emulator has all it needs: no skip."""
    try:
        scenario(*bench, *args)
    except pytest.skip.Exception as skipped:
        pytest.fail(f"skipped on the emulator of this repository: {skipped}")


def test_press_before_the_announce_of_a_restart_counts_mock(bench):
    play(suite.test_press_before_the_announce_of_a_restart_counts_hardware, bench)


def test_press_after_a_second_restart_with_the_same_counter_mock(bench):
    play(suite.test_press_after_a_second_restart_with_the_same_counter_hardware, bench)


def test_ring_lit_again_after_a_second_restart_with_the_same_counter_mock(bench):
    play(suite.test_ring_lit_again_after_a_second_restart_with_the_same_counter_hardware, bench)


def test_servo_set_again_after_a_second_restart_with_the_same_counter_mock(bench):
    play(suite.test_servo_set_again_after_a_second_restart_with_the_same_counter_hardware, bench)


@pytest.mark.parametrize("how", ["announced late", "same counter"])
def test_moisture_reading_is_never_zero_after_a_restart_mock(bench, how):
    play(suite.test_moisture_reading_is_never_zero_after_a_restart_hardware, bench, how)


def test_a_late_announce_that_leaves_too_early_is_not_a_verdict(bench, monkeypatch):
    monkeypatch.setattr(suite, "LATE_MS", 100)  # shorter than the click and the wait
    with pytest.raises(AssertionError, match="scenario not played"):
        suite.test_press_before_the_announce_of_a_restart_counts_hardware(*bench)


def test_a_second_restart_that_comes_too_late_is_not_a_verdict(bench, monkeypatch):
    monkeypatch.setattr(suite, "SECOND_MS", 600)  # after the second announce: 1, 2, 1
    with pytest.raises(AssertionError, match="scenario not played"):
        suite.test_ring_lit_again_after_a_second_restart_with_the_same_counter_hardware(*bench)


SAME_COUNTER = [
    (suite.test_ring_lit_again_after_a_second_restart_with_the_same_counter_hardware,),
    (suite.test_servo_set_again_after_a_second_restart_with_the_same_counter_hardware,),
    (suite.test_moisture_reading_is_never_zero_after_a_restart_hardware, "same counter"),
]


@pytest.mark.parametrize("scenario", SAME_COUNTER, ids=lambda s: s[0].__name__)
def test_a_slow_serial_link_does_not_spoil_the_second_restart(bench, scenario):
    # 160 ms for a command and its answer, three times the bench: the counter 1 still comes
    # twice, because the second restart is sent first and the delay only brings them closer.
    bench[0]._transport.serial.latency_ms = 80
    play(scenario[0], bench, *scenario[1:])


def test_a_click_that_may_follow_the_second_restart_is_not_a_verdict(bench):
    bench[0]._transport.serial.latency_ms = 80
    with pytest.raises(AssertionError, match="scenario not played: the commands took"):
        suite.test_press_after_a_second_restart_with_the_same_counter_hardware(*bench)


def test_the_press_after_a_second_restart_stands_the_latency_of_the_bench(bench):
    bench[0]._transport.serial.latency_ms = 25
    play(suite.test_press_after_a_second_restart_with_the_same_counter_hardware, bench)


class OlderEmulator:
    """An emulator of protocol 5: no delay, and no restart before a counter above 1."""

    def __init__(self):
        self.lines = []

    def plug(self, kind):
        self.lines.append("plug " + kind)
        return "ee01000000000001"

    def restart(self, device_id, late_ms=None):
        if late_ms is not None:
            raise EmulatorError("wrong number of arguments")
        raise EmulatorError("restart not visible yet")

    def reset(self):
        self.lines.append("reset")


def test_the_scenarios_skip_on_an_emulator_without_the_delay():
    with pytest.raises(pytest.skip.Exception, match="has no `restart <id> <ms>`"):
        suite.test_press_before_the_announce_of_a_restart_counts_hardware(OlderEmulator(), None)
    with pytest.raises(pytest.skip.Exception, match="has no `restart <id> <ms>`"):
        suite.test_moisture_reading_is_never_zero_after_a_restart_hardware(
            OlderEmulator(), None, "announced late"
        )


@pytest.mark.parametrize(
    "scenario",
    [
        suite.test_press_after_a_second_restart_with_the_same_counter_hardware,
        suite.test_ring_lit_again_after_a_second_restart_with_the_same_counter_hardware,
        suite.test_servo_set_again_after_a_second_restart_with_the_same_counter_hardware,
    ],
)
def test_the_scenarios_skip_on_an_emulator_that_refuses_the_second_restart(scenario, monkeypatch):
    monkeypatch.setattr(suite, "time", types.SimpleNamespace(sleep=lambda s: None))
    emu = OlderEmulator()
    with pytest.raises(pytest.skip.Exception, match="cannot announce the counter 1 twice"):
        scenario(emu, None)
    assert emu.lines == ["plug keycap", "reset"]  # left empty for the next test
