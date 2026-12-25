"""The stability test of the SCD4x, played on the simulated sensor."""

import runpy
import sys
import time
from pathlib import Path

import pytest

from tests.fake_machine.scd4x_sensor import FakeSCD4x, attach
from tests.runner.executor import load_driver_mock

EXAMPLE = Path(__file__).parent.parent / "lib" / "scd4x" / "examples" / "stability_test.py"


@pytest.fixture
def play(monkeypatch, capsys):
    """Run the example, the sensor unplugged between two times in s; return its lines."""

    def run(unplugged=(0, 0)):
        load_driver_mock("scd4x", None)
        clock = attach()
        sensor = FakeSCD4x(clock)
        start = clock.now

        def sleep_ms(ms):
            clock.sleep_ms(ms)
            sensor.present = not unplugged[0] <= (clock.now - start) / 1000 < unplugged[1]

        monkeypatch.setattr(time, "sleep_ms", sleep_ms, raising=False)
        monkeypatch.setattr(time, "ticks_ms", clock.ticks_ms, raising=False)
        monkeypatch.setattr(time, "ticks_add", lambda ticks, delta: ticks + delta, raising=False)
        monkeypatch.setattr(sys.modules["machine"], "I2C", lambda bus: sensor)
        runpy.run_path(str(EXAMPLE))
        return capsys.readouterr().out.splitlines()

    return run


def _data(lines):
    header = next(i for i, line in enumerate(lines) if line.startswith("elapsed_s"))
    return [line.split(",") for line in lines[header + 1 :] if not line.startswith("#")]


def test_stability_example_gives_a_line_every_30_s_mock(play):
    lines = play()
    data = _data(lines)
    assert [int(row[0]) for row in data] == list(range(30, 3601, 30))
    assert {int(row[6]) for row in data} <= {5, 6, 7}
    assert lines[-1] == "# end: CO2 from 500 to 500 ppm, 0 errors"


def test_stability_example_keeps_its_summary_without_the_sensor_mock(play):
    lines = play(unplugged=(3500, 10000))
    assert lines[-1].startswith("# end: CO2 from 500 to 500 ppm, ")
    assert lines[-2].startswith("# not stopped: SCD4XCommunicationError")


def test_stability_example_prints_one_error_per_line_mock(play):
    lines = play(unplugged=(1000, 1090))
    data = _data(lines)
    printed = [line for line in lines if line.startswith("# SCD4XCommunicationError")]
    assert 3 <= len(printed) <= 4
    assert int(data[-1][7]) > 300
    assert int(data[-1][6]) >= 5
