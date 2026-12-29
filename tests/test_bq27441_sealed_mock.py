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
SET_CFGUPDATE = 0x0013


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


# --------------------------------------------------
# An error during a session: the gauge must not stay in CONFIG UPDATE.
# --------------------------------------------------


def config_mode(i2c):
    return bool(i2c._registers[bq27441_gauge.FLAGS][0] & bq27441_gauge.CFGUPMODE)


def fail_once(i2c, method, reg):
    """Make the next access of `method` to the register `reg` raise OSError."""
    real = getattr(i2c, method)

    def access(addr, r, *args, **kwargs):
        if r == reg:
            setattr(i2c, method, real)
            raise OSError(5)
        return real(addr, r, *args, **kwargs)

    setattr(i2c, method, access)


BLOCK_CONTROL, BLOCK_CLASS, BLOCK_OFFSET, BLOCK_CHECKSUM = 0x61, 0x3E, 0x3F, 0x60


@pytest.mark.parametrize("reg", [BLOCK_CONTROL, BLOCK_CLASS, BLOCK_OFFSET, BLOCK_CHECKSUM])
def test_a_failed_write_of_a_setting_leaves_the_configuration(board, reg):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    fail_once(i2c, "writeto_mem", reg)
    with pytest.raises(OSError):
        gauge.set_capacity(1000)
    assert not config_mode(i2c)
    assert i2c.gauge.commands[-1] != SET_CFGUPDATE
    assert gauge.set_capacity(1000) is True


@pytest.mark.parametrize("reg", [BLOCK_CONTROL, BLOCK_CLASS, BLOCK_OFFSET])
def test_a_failed_read_of_a_setting_leaves_the_configuration(board, reg):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    fail_once(i2c, "writeto_mem", reg)
    with pytest.raises(OSError):
        gauge.soc1_set_threshold()
    assert not config_mode(i2c)


@pytest.mark.parametrize("step", ["block_data_control", "block_data_class"])
def test_a_refused_step_leaves_the_configuration(board, monkeypatch, step):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    monkeypatch.setattr(gauge, step, lambda *args: False)
    assert gauge.set_capacity(1000) is False
    assert not config_mode(i2c)
    assert gauge.soc1_set_threshold() == 0
    assert not config_mode(i2c)


def test_an_error_while_entering_leaves_the_configuration(board):
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    fail_once(i2c, "readfrom_mem", bq27441_gauge.FLAGS)
    with pytest.raises(OSError):
        gauge.enter_config(True)
    assert not config_mode(i2c)
    assert gauge._user_config_control is False


def test_an_error_keeps_the_session_of_the_program(board):
    # The program entered the configuration: it leaves it.
    device, i2c, _ = board
    gauge = device.BQ27441(i2c)
    assert gauge.enter_config(True) is True
    fail_once(i2c, "writeto_mem", BLOCK_CLASS)
    with pytest.raises(OSError):
        gauge.set_capacity(1000)
    assert config_mode(i2c)
    assert gauge.exit_config() is True
    assert not config_mode(i2c)
