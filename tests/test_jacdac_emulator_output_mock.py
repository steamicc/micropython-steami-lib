"""The emulator's loop, run() itself, while a long answer leaves on its slow serial port."""

import json
import sys
import types

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeWire,
    cleanup_jacdac,
    frame,
    load_jacdac,
)

BYTE_US = 87  # one byte at 115200 baud
TURN_US = 200  # what a turn costs besides its writes
GET_EVERY_US = 20_000
SLIDER = "ee03000000000001"


class Bench:
    """run() on a simulated wire: its stdin is scripted, its stdout blocks as a serial port."""

    def __init__(self, monkeypatch):
        self.clock = FakeClock()
        self.wire = FakeWire(self.clock)
        load_jacdac(clock=self.clock)
        import jacdac_emulator as board  # after load_jacdac: it takes the patched clock

        self.board = board
        machine = sys.modules["machine"]
        port = sys.modules["jacdac_port_stm32wb"]
        monkeypatch.setattr(port, "UART", lambda *args, **kwargs: self.wire.uart_b)
        pin = lambda *args, **kwargs: self.wire.tx_b  # noqa: E731
        pin.ALT, pin.ALT_OPEN_DRAIN = machine.Pin.ALT, machine.Pin.ALT_OPEN_DRAIN
        pin.PULL_UP, pin.AF7_USART1 = machine.Pin.PULL_UP, machine.Pin.AF7_USART1
        monkeypatch.setattr(port, "Pin", pin)
        monkeypatch.setitem(
            sys.modules, "select", types.SimpleNamespace(poll=lambda: self, POLLIN=1)
        )
        self.monkeypatch = monkeypatch
        self.input = ""
        self.output = ""
        self.turns = []  # the time each turn started
        self.actions = []  # [condition, callable], run once each, in order
        self.ask_gets = False
        self.asked = []  # when the board under test sent each get
        self.answered = []  # when the emulator answered each
        self.next_get = None
        self.start = self.clock.us
        self.limit = 2_000_000  # how long run() is left running
        self.wire.on_tick.append(self._board_under_test)
        send = self.wire.uart_b.write

        def answer(data):
            if data[4:12] == bytes.fromhex(SLIDER) and data[14:16] == b"\x01\x11":
                self.answered.append(self.clock.us)
            return send(data)

        self.wire.uart_b.write = answer

    def _board_under_test(self):
        if self.ask_gets and self.clock.us >= self.next_get:
            self.asked.append(self.clock.us)
            self.next_get += GET_EVERY_US
            self.wire.inject(frame(bytes.fromhex(SLIDER), 0x01, 1, 0x1101))

    # select.poll()

    def register(self, *args):
        pass

    def ipoll(self, timeout):
        if not self.input:  # the last question of a turn about stdin
            self._turn()
        return iter([(self, 1)] if self.input else [])

    def _turn(self):
        self.clock.advance(TURN_US)
        self.turns.append(self.clock.us)
        if self.actions and self.actions[0][0]():
            self.actions.pop(0)[1]()
        if self.clock.us - self.start > self.limit:
            raise KeyboardInterrupt

    # sys.stdin and sys.stdout

    def read(self, n):
        data, self.input = self.input[:n], self.input[n:]
        return data

    def write(self, text):
        self.output += text
        self.clock.advance((len(text) + text.count("\n")) * BYTE_US)  # "\n" goes out as "\r\n"
        return len(text)

    # The script of a test

    def when(self, condition, action):
        self.actions.append([condition, action])

    def send(self, *lines):
        self.input += "".join(line + "\n" for line in lines)

    def lines(self):
        return self.output.split("\n")

    def run(self):
        with self.monkeypatch.context() as patch:  # in the test: pytest sets stdout per phase
            patch.setattr(sys, "stdin", self)
            patch.setattr(sys, "stdout", self)
            self.board.run()


@pytest.fixture
def bench(monkeypatch):
    cleanup_jacdac()
    yield Bench(monkeypatch)
    monkeypatch.undo()
    cleanup_jacdac()


def long_answer(bench):
    """A module whose `state` answer is about 2 KB, as a ring with many writes."""
    bench.when(lambda: True, lambda: bench.send("plug slider"))

    def fill():
        import emulator_core

        slot = next(iter(bench.emulator.slots.values()))
        slot.model.writes.extend((1, 2, bytes(24)) for _ in range(emulator_core.MAX_LOG))

    bench.when(lambda: '"id"' in bench.output, fill)


@pytest.fixture
def traced(bench, monkeypatch):
    """bench, with the emulator of run() at hand."""
    import emulator_core

    class Traced(emulator_core.Emulator):
        def __init__(self):
            super().__init__()
            bench.emulator = self

    monkeypatch.setattr(bench.board, "Emulator", Traced)
    return bench


def answers(bench):
    return [json.loads(line[3:]) for line in bench.lines() if line.startswith("OK ")]


def start_gets(bench):
    bench.ask_gets = True
    bench.next_get = bench.clock.us + 1000


def test_gets_are_answered_while_a_long_answer_is_sent(traced):
    bench = traced
    long_answer(bench)

    def ask_state():
        start_gets(bench)
        bench.send("state " + SLIDER)

    bench.when(lambda: True, ask_state)
    bench.limit = 600_000
    bench.run()
    state = answers(bench)[-1]
    assert len(state["writes"]) == 32  # whole, and the protocol as before
    assert len(json.dumps(state)) > 1500
    assert len(bench.asked) >= 10
    delays = [b - a for a, b in zip(bench.asked, bench.answered)]
    assert len(bench.answered) >= len(bench.asked) - 1
    assert max(delays) < 10_000  # the library waits 30 ms


def test_no_turn_lasts_more_than_a_few_ms(traced):
    bench = traced
    long_answer(bench)
    bench.when(lambda: True, lambda: bench.send("state " + SLIDER))
    bench.limit = 600_000
    bench.run()
    assert '"writes"' in bench.output
    assert max(b - a for a, b in zip(bench.turns, bench.turns[1:])) < 5_000


def test_commands_received_while_sending_are_answered_after_in_order(traced):
    bench = traced
    long_answer(bench)
    bench.when(lambda: True, lambda: bench.send("state " + SLIDER))
    bench.when(
        lambda: '"kind"' in bench.output,
        lambda: bench.send("hello", "nonsense", "state " + SLIDER),
    )
    sent_in_pieces = []
    bench.when(lambda: True, lambda: sent_in_pieces.append(bench.output.endswith("\n")))
    bench.limit = 900_000
    bench.run()
    assert sent_in_pieces == [False]  # the commands arrived before the end of the answer
    lines = bench.lines()
    assert lines[0].startswith("READY ") and lines[-1] == ""
    assert [line.split()[0] for line in lines[1:-1]] == ["OK", "OK", "OK", "ERR", "OK"]
    assert [sorted(a)[:1] for a in answers(bench)] == [
        ["id"],
        ["commands"],
        ["impl"],
        ["commands"],
    ]


def test_a_log_line_does_not_cut_an_answer(traced, monkeypatch):
    bench = traced
    long_answer(bench)
    bench.when(lambda: True, lambda: bench.send("state " + SLIDER))
    step = bench.board.step
    failing = []

    def broken_once(*args):
        out = step(*args)
        if failing:
            failing.pop()
            raise RuntimeError("boom")
        return out

    monkeypatch.setattr(bench.board, "step", broken_once)
    bench.when(lambda: '"kind"' in bench.output, lambda: failing.append(1))
    bench.limit = 600_000
    bench.run()
    assert len(answers(bench)) == 2
    assert bench.lines()[-2] == "LOG turn error: RuntimeError('boom')"


def test_an_error_on_every_turn_does_not_pile_up_nor_hide_the_answers(traced, monkeypatch):
    bench = traced

    def broken(now_ms):
        raise RuntimeError("due broke " + "x" * 60)

    def break_due():
        bench.emulator.due = broken

    bench.when(lambda: True, break_due)
    bench.when(lambda: bench.clock.us - bench.start > 300_000, lambda: bench.send("hello"))
    bench.limit = 500_000
    bench.run()
    assert any(line.startswith("LOG loop error") for line in bench.lines())
    assert answers(bench)[0]["impl"] == "micropython"  # not behind 1000 LOG lines


def test_ctrl_c_during_a_long_answer_ends_the_loop(traced):
    bench = traced
    long_answer(bench)
    bench.when(lambda: True, lambda: bench.send("state " + SLIDER))

    def ctrl_c():
        raise KeyboardInterrupt

    bench.when(lambda: '"kind"' in bench.output, ctrl_c)
    bench.run()  # returns
    assert bench.clock.us - bench.start < 600_000


def test_only_log_lines_are_dropped_and_nothing_waits_at_rest(bench):
    from emulator_core import CHUNK, MAX_WAITING, Output

    output = Output()
    assert output.piece() == ""
    answer_lines = ["OK " + str(n) * 100 for n in range(MAX_WAITING + 2)]
    for line in answer_lines:
        output.put(line)
    output.put("LOG dropped")
    pieces = []
    while output.lines:
        pieces.append(output.piece())
    assert "".join(pieces).split("\n")[:-1] == answer_lines  # every answer, whole, in order
    assert max(len(piece) for piece in pieces) <= CHUNK + 1
    output.put("LOG kept")
    assert output.piece() == "LOG kept\n" and output.piece() == ""
