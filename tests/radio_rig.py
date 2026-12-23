"""The fake clock, timers and radio shared by the Radio mock tests.

Rig, make_timer and the rig fixture of test_steami_radio_mock.py, moved here
so that test_steami_radio_messages_mock.py reuses them.
"""

import sys
import time
import types
from pathlib import Path

import pytest

from tests.fake_machine import bluetooth as fake_bt
from tests.fake_machine import micropython_stub
from tests.fake_machine.bluetooth import FakeBLE

ROOT = Path(__file__).parent.parent


class Rig(object):
    """The fake clock, its one-shot timers and the radio of the test."""

    def __init__(self):
        self.now = 0
        self.timers = []
        self.ble = FakeBLE()
        self.ble.clock = lambda: self.now
        self.on_ms = None  # called after each millisecond
        self.drop = 0  # timer callbacks the scheduler drops (queue full)

    def ticks_ms(self):
        return self.now

    def advance(self, ms):
        for _ in range(ms):
            self.now += 1
            ble = self.ble
            scanning = ble.scanning
            if scanning is not None and scanning[0] and self.now - ble.scan_started >= scanning[0]:
                ble.finish_scan()
            for t in list(self.timers):
                if t.active and self.now >= t.due:
                    t.active = False
                    if self.drop:
                        self.drop -= 1
                        continue
                    t.callback(t)
            ble.pump()
            if self.on_ms is not None:
                self.on_ms()

    def armed(self):
        return [t for t in self.timers if t.active]


def make_timer(rig):
    class FakeTimer(object):
        """machine.Timer: a one-shot soft timer on the fake clock."""

        ONE_SHOT = 0
        PERIODIC = 1

        def __init__(self, timer_id=-1, mode=PERIODIC, period=-1, callback=None):
            assert timer_id == -1
            assert mode == FakeTimer.ONE_SHOT
            self.period = period
            self.due = rig.now + period
            self.callback = callback
            self.active = True
            rig.timers.append(self)

        def deinit(self):
            self.active = False

    return FakeTimer


@pytest.fixture
def rig(monkeypatch):
    """A Rig, with the steami package loaded over the fakes."""
    r = Rig()
    machine = types.ModuleType("machine")
    machine.Timer = make_timer(r)
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.setitem(sys.modules, "bluetooth", fake_bt.module(r.ble))
    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    monkeypatch.setattr(time, "ticks_ms", r.ticks_ms, raising=False)
    monkeypatch.setattr(time, "ticks_add", lambda a, b: a + b, raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    monkeypatch.setattr(time, "sleep_ms", r.advance, raising=False)
    monkeypatch.syspath_prepend(str(ROOT / "lib" / "steami"))
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            monkeypatch.delitem(sys.modules, name)
    import steami
    import steami.radio

    # Nothing at random unless a test asks for it: every turn lasts 300 ms.
    monkeypatch.setattr(steami.radio, "getrandbits", lambda bits: 0)
    r.turn_ms = steami.radio._turn_ms
    monkeypatch.setattr(steami.radio, "_turn_ms", lambda: 300)
    r.steami = steami
    r.Radio = steami.Radio
    r.lines = []
    steami.Steami.set_logger(r.lines.append)
    yield r
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            del sys.modules[name]
