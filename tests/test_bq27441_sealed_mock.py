"""The BQ27441 driver with a gauge that takes its time, as the real one.

After a soft reset, which ends every write of a setting, the gauge starts again
in 1 s to 3 s, sealed, and refuses the unseal keys for 4 s. A refused key starts
these 4 s again.
"""

import pytest

from tests.fake_machine import bq27441_gauge
from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

ADDRESS = 0x55
UNSEAL_KEY = 0x8000
SOFT_RESET = 0x0042


@pytest.fixture
def board(monkeypatch):
    """A new gauge, sealed, and the time that only moves in the pauses of the driver."""
    clock = [0]
    i2c = FakeI2C(
        registers={0x06: [0x09, 0x00], **dict.fromkeys(range(0x40, 0x60), 0)}, address=ADDRESS
    )
    bq27441_gauge.attach(i2c, ADDRESS, now=lambda: clock[0])
    i2c.gauge.sealed = True
    device, _ = load_driver_mock("bq27441", i2c)
    monkeypatch.setattr(device, "sleep_ms", lambda ms: clock.__setitem__(0, clock[0] + ms))
    monkeypatch.setattr(device, "sleep_us", lambda us: None)
    monkeypatch.setattr(device, "ticks_ms", lambda: clock[0])
    monkeypatch.setattr(device.BQ27441, "compute_block_checksum", lambda self: 0)
    yield device, i2c, clock
    cleanup_driver("bq27441")


def capacity(device, gauge):
    return gauge.capacity(device.CapacityMeasureType.DESIGN)


def test_two_capacities_in_a_row(board):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    assert capacity(device, gauge) == 650
    assert gauge.set_capacity(1000) is True
    assert capacity(device, gauge) == 1000
    assert gauge.set_capacity(650) is True
    assert capacity(device, gauge) == 650


def test_the_same_capacity_writes_nothing(board):
    device, i2c, clock = board
    gauge = device.BQ27441(i2c)
    i2c.gauge.commands.clear()
    start = clock[0]
    assert gauge.set_capacity(650) is True
    assert i2c.gauge.commands == []
    assert clock[0] == start


def test_a_refused_key_is_sent_again_only_once(board):
    device, i2c, clock = board
    gauge = device.BQ27441(i2c)
    i2c.gauge._key = lambda: None  # a gauge with another key
    i2c.gauge.commands.clear()
    start = clock[0]
    assert gauge.set_capacity(1000) is False
    assert i2c.gauge.commands.count(UNSEAL_KEY) == 4
    assert SOFT_RESET not in i2c.gauge.commands
    assert clock[0] - start < 10000


def test_a_gauge_that_never_starts_fails_after_the_timeout(board):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    i2c.gauge._ready_at = 1 << 40
    i2c.gauge.commands.clear()
    assert gauge.set_capacity(1000) is False
    assert UNSEAL_KEY not in i2c.gauge.commands


def test_unseal_always_sends_the_key_twice(board):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    i2c.gauge.commands.clear()
    gauge.unseal()
    assert i2c.gauge.commands == [UNSEAL_KEY, UNSEAL_KEY]
