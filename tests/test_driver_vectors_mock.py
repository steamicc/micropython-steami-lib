"""Mock tests of the drivers with the cases shared with arduino-steami-lib.

The cases are in ``tests/vectors/<driver>.json``, whose format is described in
``tests/vectors/README.md``. arduino-steami-lib runs the same files on its
drivers, for Arduino and CODAL.
"""

import json
from pathlib import Path

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

VECTORS = Path(__file__).parent / "vectors"

# For each file: the folder under lib/, the class, and the names of the values
# of the methods which return a tuple.
DRIVERS = {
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
    bytes does not set its auto-increment bit.
    """

    def __init__(self, address, auto_increment_bit):
        self.address = address
        self.bit = auto_increment_bit
        self.values = {}

    def set(self, blocks):
        for start, text in blocks.items():
            for offset, value in enumerate(bytes.fromhex(text)):
                self.values[int(start, 16) + offset] = value

    def readfrom_mem(self, address, reg, nbytes):
        if address != self.address:
            raise OSError("no chip at this address")
        step = 1 if not self.bit or reg & self.bit else 0
        first = reg & ~self.bit
        return bytes(self.values.get(first + i * step, 0) for i in range(nbytes))

    def readfrom_mem_into(self, address, reg, buf):
        buf[:] = self.readfrom_mem(address, reg, len(buf))

    def writeto_mem(self, address, reg, buf):
        if address != self.address:
            raise OSError("no chip at this address")
        for offset, value in enumerate(bytes(buf)):
            self.values[(reg & ~self.bit) + offset] = value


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
        with pytest.raises((OSError, ValueError)):
            call()
        return
    result = call()
    if expected is None:
        return
    if isinstance(expected, dict):
        assert dict(zip(fields[where], result)) == pytest.approx(expected, abs=tolerance), where
    elif isinstance(expected, bool):
        assert result is expected, where
    else:
        assert result == pytest.approx(expected, abs=tolerance), where


@pytest.mark.parametrize(("name", "data", "case"), list(cases()))
def test_shared_case(name, data, case):
    driver = DRIVERS[name]
    chip = RegisterChip(int(data["address"], 16), int(data.get("auto_increment_bit", "0"), 16))
    chip.set(data["registers"])
    chip.set(case.get("registers", {}))
    module, _ = load_driver_mock(driver["folder"], chip, name)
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
