"""Mock tests of the drivers with the cases shared with arduino-steami-lib.

The cases are in ``tests/vectors/<driver>.json``, whose format is described in
``tests/vectors/README.md``. arduino-steami-lib runs the same files on its
drivers, for Arduino and CODAL.
"""

import json
import math
from pathlib import Path

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

VECTORS = Path(__file__).parent / "vectors"

# For each file: the folder under lib/, the class, and the names of the values
# of the methods which return a tuple.
DRIVERS = {
    "bme280": {
        "folder": "bme280",
        "class": "BME280",
        "fields": {
            "read": ("temperature", "pressure", "humidity"),
            "read_one_shot": ("temperature", "pressure", "humidity"),
        },
    },
    "bq27441": {"folder": "bq27441", "class": "BQ27441", "fields": {}},
    "ism330dl": {
        "folder": "ism330dl",
        "class": "ISM330DL",
        "fields": {
            "acceleration_raw": ("x", "y", "z"),
            "acceleration_g": ("x", "y", "z"),
            "acceleration_ms2": ("x", "y", "z"),
            "gyroscope_raw": ("x", "y", "z"),
            "gyroscope_dps": ("x", "y", "z"),
            "gyroscope_rads": ("x", "y", "z"),
            "get_accel_offset": ("x", "y", "z"),
            "motion": ("type", "value"),
        },
    },
    "lis2mdl": {
        "folder": "lis2mdl",
        "class": "LIS2MDL",
        "fields": {
            "magnetic_field": ("x", "y", "z"),
            "magnetic_field_raw": ("x", "y", "z"),
            "magnetic_field_ut": ("x", "y", "z"),
            "calibrated_field": ("x", "y", "z"),
            "calibrate_apply": ("x", "y", "z"),
            "read_hw_offsets": ("x", "y", "z"),
            "read_one_shot": ("x", "y", "z"),
            "read_calibration": ("x_off", "y_off", "z_off", "x_scale", "y_scale", "z_scale"),
        },
    },
    "wsen_hids": {
        "folder": "wsen-hids",
        "class": "WSEN_HIDS",
        "fields": {
            "read": ("humidity", "temperature"),
            "read_one_shot": ("humidity", "temperature"),
        },
    },
}


class RegisterChip:
    """An I2C bus with one chip made of registers.

    As the real chip, it reads the same register again when a read of several
    bytes does not set its auto-increment bit. A one-shot measure is over at
    once: the bits which start it take the value of the end of the measure. A
    subcommand of the control register changes registers, or chooses what this
    register answers.
    """

    def __init__(self, data, effects):
        self.address = int(data["address"], 16)
        self.bit = int(data.get("auto_increment_bit", "0"), 16)
        self.one_shot = {k: int(v, 16) for k, v in data.get("one_shot", {}).items()}
        self.mask = int(data.get("address_mask", "FF"), 16) & ~self.bit
        control = data.get("control", {})
        self.control = int(control["register"], 16) if control else None
        self.answers = {int(k, 16): int(v, 16) for k, v in control.get("answers", {}).items()}
        effects = {**control.get("effects", {}), **effects}
        self.effects = {int(k, 16): blocks for k, blocks in effects.items()}
        self.values = {}

    def scan(self):
        return [self.address]

    def subcommand(self):
        return self.values.get(self.control, 0) | self.values.get(self.control + 1, 0) << 8

    def set(self, blocks):
        for start, text in blocks.items():
            for offset, value in enumerate(bytes.fromhex(text)):
                self.values[int(start, 16) + offset] = value

    def readfrom_mem(self, address, reg, nbytes):
        if address != self.address:
            raise OSError("no chip at this address")
        step = 1 if not self.bit or reg & self.bit else 0
        first = reg & self.mask
        if first == self.control:
            first = self.answers.get(self.subcommand(), first)
        return bytes(self.values.get(first + i * step, 0) for i in range(nbytes))

    def readfrom_mem_into(self, address, reg, buf):
        buf[:] = self.readfrom_mem(address, reg, len(buf))

    def writeto_mem(self, address, reg, buf):
        if address != self.address:
            raise OSError("no chip at this address")
        for offset, value in enumerate(bytes(buf)):
            target = (reg & self.mask) + offset
            one_shot = self.one_shot
            if (
                target == one_shot.get("register")
                and value & one_shot["mask"] == one_shot["value"]
            ):
                value = value & ~one_shot["mask"] | one_shot.get("then", 0)
            self.values[target] = value
            # The subcommand runs at its second byte.
            if self.control is not None and target == self.control + 1:
                self.set(self.effects.get(self.subcommand(), {}))


class Clock:
    """The time of the driver: a wait is over at once, and counts all the same."""

    def __init__(self):
        self.now = 0

    def sleep_ms(self, ms):
        self.now += ms

    def ticks_ms(self):
        return self.now


def cases():
    for name in DRIVERS:
        data = json.loads((VECTORS / f"{name}.json").read_text())
        for case in data["cases"]:
            marks = []
            if "python" in case.get("differs", {}):
                marks.append(pytest.mark.xfail(reason=case["differs"]["python"], strict=True))
            yield pytest.param(name, data, case, id=f"{name}: {case['name']}", marks=marks)


def check(step, call, fields, tolerance):
    expected = step.get("expect")
    where = step["call"]
    if expected == "error":
        try:
            result = call()
        except (OSError, ValueError):
            return
        values = result if isinstance(result, tuple) else (result,)
        assert all(isinstance(v, float) and math.isnan(v) for v in values), where
        return
    result = call()
    if expected is None:
        return
    if isinstance(expected, dict):
        assert dict(zip(fields[where], result)) == pytest.approx(expected, abs=tolerance), where
    elif isinstance(expected, str):
        assert (result or "") == expected, where
    elif isinstance(expected, bool):
        assert result is expected, where
    else:
        assert result == pytest.approx(expected, abs=tolerance), where


@pytest.mark.parametrize(("name", "data", "case"), list(cases()))
def test_shared_case(name, data, case):
    driver = DRIVERS[name]
    chip = RegisterChip(data, case.get("effects", {}))
    chip.set(data["registers"])
    chip.set(case.get("registers", {}))
    module, _ = load_driver_mock(driver["folder"], chip, name)
    clock = Clock()
    module.sleep_ms = clock.sleep_ms
    module.ticks_ms = clock.ticks_ms
    device = None
    try:
        for step in case["steps"]:
            if "registers" in step:
                chip.set(step["registers"])
            elif step["call"] == "begin":

                def begin():
                    return getattr(module, driver["class"])(chip)

                if step.get("expect") == "error":
                    check(step, begin, driver["fields"], data["tolerance"])
                else:
                    device = begin()
            else:
                method = getattr(device, step["call"])
                args = step.get("args", {})
                check(step, lambda m=method, a=args: m(**a), driver["fields"], data["tolerance"])
    finally:
        cleanup_driver(driver["folder"], name)
    for start, text in case.get("after", {}).items():
        size = len(bytes.fromhex(text))
        left = bytes(chip.values.get(int(start, 16) + i, 0) for i in range(size))
        assert left.hex(" ").upper() == text, f"registers from {start}"


def test_every_file_of_a_driver_is_run():
    files = {path.stem for path in VECTORS.glob("*.json")} - {"radio_msg"}
    assert files == set(DRIVERS)
