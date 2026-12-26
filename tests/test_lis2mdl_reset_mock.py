"""The LIS2MDL is never reset during a measurement: that makes the next temperature wrong."""

import pytest

from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

CFG_REG_A = 0x60
WHO_AM_I = 0x4F
IDLE = 0b11
SOFT_RST = 0x20


class MeasuringLis2mdl(FakeI2C):
    """A LIS2MDL that notes each reset, and whether a measurement could still be running."""

    def __init__(self, clock):
        super().__init__(registers={WHO_AM_I: 0x40, CFG_REG_A: IDLE}, address=0x1E)
        self._clock = clock
        self._idle_since = -1000
        self.resets = []

    def writeto_mem(self, addr, reg, buf, *, addrsize=8):
        value = bytes(buf)[0]
        was_idle = self._registers[CFG_REG_A][0] & 0b11 == IDLE
        super().writeto_mem(addr, reg, buf, addrsize=addrsize)
        if reg != CFG_REG_A:
            return
        if value & SOFT_RST:
            self.resets.append(was_idle and self._clock[0] - self._idle_since >= 10)
            self._registers[CFG_REG_A] = bytes([IDLE])  # the value after a reset
        elif not was_idle and value & 0b11 == IDLE:
            self._idle_since = self._clock[0]


@pytest.fixture
def chip(monkeypatch):
    device, _ = load_driver_mock("lis2mdl", None)
    clock = [0]

    def sleep_ms(ms):
        clock[0] += ms

    monkeypatch.setattr(device, "sleep_ms", sleep_ms)
    yield MeasuringLis2mdl(clock), clock, device.LIS2MDL
    cleanup_driver("lis2mdl")


def test_mock_second_driver_lets_the_measurement_end(chip):
    i2c, _, driver = chip
    driver(i2c)  # leaves the chip in continuous mode
    driver(i2c)
    assert i2c.resets == [True, True]


def test_mock_soft_reset_lets_the_measurement_end(chip):
    i2c, _, driver = chip
    driver(i2c).soft_reset()
    assert i2c.resets == [True, True]


def test_mock_an_idle_chip_adds_no_wait(chip):
    i2c, clock, driver = chip
    driver(i2c)
    assert clock[0] == 10
