"""Mock tests of the skip of the scenarios of external sensors."""

from tests.runner.external import skip_reason

SCENARIO = {
    "driver": "scd4x",
    "external": True,
    "i2c": {"id": '"I2CEXT"'},
    "i2c_address": 0x62,
}


class _Bridge:
    def __init__(self, answer):
        self.answer = answer
        self.scripts = []

    def run_raw_script(self, script):
        self.scripts.append(script)
        return self.answer


def test_missing_sensor_gives_a_reason_and_is_looked_for_once_mock():
    bridge, found = _Bridge(False), {}
    for _ in range(2):
        assert skip_reason(SCENARIO, bridge, found) == 'no scd4x at 0x62 on I2C("I2CEXT")'
    assert len(bridge.scripts) == 1
    assert '98 in I2C("I2CEXT").scan()' in bridge.scripts[0]


def test_present_sensor_is_tested_mock():
    assert skip_reason(SCENARIO, _Bridge(True), {}) is None


def test_a_chip_of_the_board_is_never_looked_for_mock():
    bridge = _Bridge(False)
    assert skip_reason({"driver": "bme280"}, bridge, {}) is None
    assert bridge.scripts == []
