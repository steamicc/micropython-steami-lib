"""The BME280 driver with a sensor that keeps its settings and takes its time.

The real sensor keeps CONFIG across a restart of the board (issue #965), may
ignore the writes to CONFIG in normal mode (issue #970), and holds its reset
values in the data registers until the end of its first measurement (#966).
"""

import pytest
import yaml

from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

ADDRESS = 0x76
STATUS, CTRL_MEAS, CONFIG, DATA = 0xF3, 0xF4, 0xF5, 0xF7
SLEEP, NORMAL = 0, 3
FILTER_16, STANDBY_1000_MS = 0x04, 0x05
MEASURE_MS = 8
RESET_DATA = bytes([0x80, 0, 0, 0x80, 0, 0, 0x80, 0])


class Sensor(FakeI2C):
    """A sensor whose first measurement in normal mode ends after MEASURE_MS."""

    def __init__(self, registers, clock):
        super().__init__(registers=registers, address=ADDRESS)
        self.clock = clock
        self.measured = self._registers[DATA]
        self._registers[DATA] = RESET_DATA
        self.done = None
        self.ignored = 0

    def mode(self):
        return self._registers[CTRL_MEAS][0] & 3

    def writeto_mem(self, addr, reg, buf, *, addrsize=8):
        if reg == CONFIG and self.mode() == NORMAL:
            self.ignored += 1
            return
        super().writeto_mem(addr, reg, buf, addrsize=addrsize)
        if reg == CTRL_MEAS:
            self.done = None if self.mode() == SLEEP else self.clock[0] + MEASURE_MS

    def readfrom_mem(self, addr, reg, nbytes, *, addrsize=8):
        if self.done is not None and self.clock[0] >= self.done:
            self._registers[DATA] = self.measured
            if self.mode() != NORMAL:
                self._registers[CTRL_MEAS] = bytes([self._registers[CTRL_MEAS][0] & ~3])
                self.done = None
        self._registers[STATUS] = b"\x08" if self.done and self.clock[0] < self.done else b"\0"
        return super().readfrom_mem(addr, reg, nbytes, addrsize=addrsize)

    def config(self):
        return self._registers[CONFIG][0]


@pytest.fixture
def bme280(monkeypatch):
    """(sensor on the bus, driver class, clock), after a program in normal mode."""
    with open("tests/scenarios/bme280.yaml", encoding="utf-8") as f:
        registers = yaml.safe_load(f)["mock_registers"]
    clock = [0]
    registers[CTRL_MEAS] = 0x27
    registers[CONFIG] = 0xB0  # FILTER_16, standby 1000 ms
    i2c = Sensor(registers, clock)
    module, _ = load_driver_mock("bme280", i2c)
    monkeypatch.setattr(module, "sleep_ms", lambda ms: clock.__setitem__(0, clock[0] + ms))
    monkeypatch.setattr(module, "ticks_ms", lambda: clock[0], raising=False)
    monkeypatch.setattr(module, "ticks_diff", lambda a, b: a - b, raising=False)
    yield i2c, module.BME280, clock
    cleanup_driver("bme280")


def test_a_new_program_starts_without_the_filter_of_the_last_one(bme280):
    i2c, driver, _ = bme280
    driver(i2c)
    assert i2c.config() == 0
    assert i2c.mode() == SLEEP
    assert i2c.ignored == 0


def test_reset_clears_the_filter(bme280):
    i2c, driver, _ = bme280
    sensor = driver(i2c)
    sensor.set_iir_filter(FILTER_16)
    sensor.reset()
    assert i2c.config() == 0


def test_the_settings_are_written_in_continuous_mode(bme280):
    i2c, driver, _ = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    sensor.set_iir_filter(FILTER_16)
    sensor.set_standby(STANDBY_1000_MS)
    assert i2c.config() == 0xB0
    assert i2c._registers[CTRL_MEAS][0] == 0x27  # continuous mode and oversampling kept
    assert i2c.ignored == 0


def test_the_settings_leave_a_sleeping_sensor_asleep(bme280):
    i2c, driver, _ = bme280
    sensor = driver(i2c)
    sensor.set_iir_filter(FILTER_16)
    assert i2c.config() == 0x10
    assert i2c.mode() == SLEEP


def test_the_first_continuous_reading_waits_for_the_first_measurement(bme280):
    i2c, driver, clock = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    start = clock[0]
    assert sensor.temperature() == pytest.approx(25.08, abs=0.01)
    assert MEASURE_MS <= clock[0] - start < 3 * MEASURE_MS


def test_the_first_reading_after_a_setting_waits_too(bme280):
    i2c, driver, _ = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    sensor.set_iir_filter(FILTER_16)
    assert sensor.read()[0] == pytest.approx(25.08, abs=0.01)


def test_the_next_continuous_readings_do_not_wait(bme280):
    i2c, driver, clock = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    sensor.read()
    start = clock[0]
    sensor.read()
    assert clock[0] == start


def test_a_late_first_reading_does_not_wait(bme280):
    i2c, driver, clock = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    clock[0] += 1000
    sensor.read()
    assert clock[0] == 1000


def test_no_wait_when_the_clock_wrapped_around(bme280):
    # ticks_diff() is negative more than six days after set_continuous().
    i2c, driver, clock = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    clock[0] = -(1 << 29)
    sensor.read()
    assert clock[0] == -(1 << 29)


def test_continuous_again_after_a_power_off(bme280):
    i2c, driver, clock = bme280
    sensor = driver(i2c)
    sensor.set_continuous()
    sensor.read()
    sensor.power_off()
    clock[0] += 1000
    sensor.power_on()
    start = clock[0]
    sensor.read()
    assert clock[0] - start >= MEASURE_MS
