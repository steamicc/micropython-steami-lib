"""A one-shot reading gives the field of its own conversion, not of the one before (issue #964).

A single conversion ends in idle mode. DRDY (STATUS_REG bit 3) stays set until
the output registers are read, even when a new conversion starts.
"""

import pytest

from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

WHO_AM_I, CFG_REG_A, STATUS, OUTX_L = 0x4F, 0x60, 0x67, 0x68
SINGLE, IDLE = 0b01, 0b11
DRDY = 0x08
CONVERSION_MS = 9


class OneShotLis2mdl(FakeI2C):
    """A LIS2MDL that converts for CONVERSION_MS and holds DRDY until a read of X, Y, Z."""

    def __init__(self, clock):
        super().__init__(
            registers={WHO_AM_I: 0x40, CFG_REG_A: IDLE, STATUS: 0, OUTX_L: bytes(6)}, address=0x1E
        )
        self.clock = clock
        self.field = 0
        self.done = None
        self.conversions = 0

    def _run(self):
        if self.done is not None and self.clock[0] >= self.done:
            self.done = None
            self._registers[OUTX_L] = self.field.to_bytes(2, "little") + bytes(4)
            self._registers[STATUS] = bytes([DRDY])
            self._registers[CFG_REG_A] = bytes([self._registers[CFG_REG_A][0] | IDLE])

    def writeto_mem(self, addr, reg, buf, *, addrsize=8):
        self._run()
        super().writeto_mem(addr, reg, buf, addrsize=addrsize)
        if reg == CFG_REG_A:
            self.done = None
            if buf[0] & 0b11 == SINGLE:
                self.done = self.clock[0] + CONVERSION_MS
                self.conversions += 1

    def readfrom_mem_into(self, addr, reg, buf, *, addrsize=8):
        self._run()
        super().readfrom_mem_into(addr, reg, buf, addrsize=addrsize)

    def readfrom_mem(self, addr, reg, nbytes, *, addrsize=8):
        self._run()
        reg &= 0x7F  # address auto-increment
        data = super().readfrom_mem(addr, reg, nbytes, addrsize=addrsize)
        if reg == OUTX_L:
            self._registers[STATUS] = b"\0"
        return data


@pytest.fixture
def mag(monkeypatch):
    """(driver in idle mode, chip, clock)."""
    device, _ = load_driver_mock("lis2mdl", None)
    clock = [0]
    monkeypatch.setattr(device, "sleep_ms", lambda ms: clock.__setitem__(0, clock[0] + ms))
    chip = OneShotLis2mdl(clock)
    driver = device.LIS2MDL(chip)
    driver.power_off()
    yield driver, chip, clock
    cleanup_driver("lis2mdl")


def readings(mag, read):
    """The X values given by read() while the field goes 10, 20, 30, 40, every 10 s."""
    _, chip, clock = mag
    values = []
    for field in (10, 20, 30, 40):
        chip.field = field
        values.append(read()[0])
        clock[0] += 10000
    return values


def test_read_one_shot(mag):
    driver, chip, _ = mag
    assert readings(mag, driver.read_one_shot) == [10, 20, 30, 40]
    assert chip.conversions == 4  # one for each reading


def test_magnetic_field_in_idle_mode(mag):
    driver, chip, _ = mag
    assert readings(mag, driver.magnetic_field) == [10, 20, 30, 40]
    assert chip.conversions == 4


def test_magnetic_field_then_temperature(mag):
    driver, _, _ = mag

    def read():
        field = driver.magnetic_field()
        driver.temperature()
        return field

    assert readings(mag, read) == [10, 20, 30, 40]


def test_trigger_then_poll(mag):
    driver, _, clock = mag

    def read():
        driver.trigger_one_shot()
        assert driver.data_ready() is False
        while not driver.data_ready():
            clock[0] += 1
        return driver.magnetic_field()

    assert readings(mag, read) == [10, 20, 30, 40]
