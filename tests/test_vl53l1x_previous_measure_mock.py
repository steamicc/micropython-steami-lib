"""A measure in progress ends in spite of the stop: set_continuous() lets it end."""

import pytest

from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock


@pytest.fixture
def driver(monkeypatch):
    """The driver module, its bus, and the milliseconds spent in its pauses."""
    i2c = FakeI2C(registers={0x010F: [0xEA, 0xCC], 0x00DE: [0x00, 0x28]}, address=0x29)
    device, _ = load_driver_mock("vl53l1x", i2c)
    pauses = []
    monkeypatch.setattr(device, "sleep_ms", pauses.append)
    yield device, i2c, pauses
    cleanup_driver("vl53l1x")


def test_mock_set_continuous_waits_for_a_measure_of_the_previous_settings(driver):
    device, i2c, pauses = driver
    tof = device.VL53L1X(i2c)
    for settings, expected in (((500,), 110), ((33, 38, "short"), 510), ((100,), 43)):
        pauses.clear()
        tof.set_continuous(*settings)
        assert pauses == [expected]


def test_mock_a_reset_goes_back_to_the_default_time(driver):
    device, i2c, pauses = driver
    tof = device.VL53L1X(i2c)
    tof.set_continuous(500)
    tof.reset()
    pauses.clear()
    tof.set_continuous(33)
    assert pauses == [110]
