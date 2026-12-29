"""Mock tests of the drivers with the cases shared with arduino-steami-lib.

The cases are in ``tests/vectors/<driver>.json``, whose format is described in
``tests/vectors/README.md``. arduino-steami-lib runs the same files on its
drivers, for Arduino and CODAL.
"""

import json
import math
from pathlib import Path

import pytest

from tests.fake_machine import FakePin
from tests.runner.executor import cleanup_driver, load_driver_mock

VECTORS = Path(__file__).parent / "vectors"

# For each file: the folder under lib/, the class, the names of the values of the
# methods which return a tuple, and the other arguments of the class.
DRIVERS = {
    "apds9960": {"folder": "apds9960", "class": "uAPDS9960", "fields": {}},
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
    "mcp23009e": {
        "folder": "mcp23009e",
        "class": "MCP23009E",
        "fields": {},
        "arguments": lambda: {"address": 0x20, "reset_pin": FakePin("RST_EXPANDER")},
    },
    "vl53l1x": {"folder": "vl53l1x", "class": "VL53L1X", "fields": {}},
    "wsen_hids": {
        "folder": "wsen-hids",
        "class": "WSEN_HIDS",
        "fields": {
            "read": ("humidity", "temperature"),
            "read_one_shot": ("humidity", "temperature"),
        },
    },
    "wsen_pads": {
        "folder": "wsen-pads",
        "class": "WSEN_PADS",
        "fields": {
            "read": ("pressure", "temperature"),
            "read_one_shot": ("pressure", "temperature"),
        },
    },
}


class RegisterChip:
    """An I2C bus with one chip made of registers.

    As the real chip, it reads the same register again when a read of several
    bytes does not set its auto-increment bit. A one-shot measure is over at
    once: the bits which start it take the value of the end of the measure. A
    subcommand of the control register changes registers, or chooses what this
    register answers. A FIFO gives its batches one after the other.
    """

    def __init__(self, data, effects, batches=()):
        self.address = int(data["address"], 16)
        self.bit = int(data.get("auto_increment_bit", "0"), 16)
        self.one_shot = {k: int(v, 16) for k, v in data.get("one_shot", {}).items()}
        self.address_bits = 8 * data.get("address_size", 1)
        every_bit = "F" * (self.address_bits // 4)
        self.mask = int(data.get("address_mask", every_bit), 16) & ~self.bit
        self.writes_to = {int(k, 16): int(v, 16) for k, v in data.get("writes_to", {}).items()}
        control = data.get("control", {})
        self.control = int(control["register"], 16) if control else None
        self.answers = {int(k, 16): int(v, 16) for k, v in control.get("answers", {}).items()}
        effects = {**control.get("effects", {}), **effects}
        self.effects = {int(k, 16): blocks for k, blocks in effects.items()}
        self.values = {}
        fifo = data.get("fifo", {})
        self.fifo = int(fifo["register"], 16) if fifo else None
        self.fifo_width = fifo.get("width", 1)
        self.fifo_level = int(fifo.get("level", "0"), 16)
        self.fifo_status = int(fifo.get("status", "0"), 16)
        self.batches = [bytearray.fromhex(batch) for batch in batches]
        self.count_fifo()

    def count_fifo(self):
        if self.fifo is not None:
            while self.batches and not self.batches[0]:
                del self.batches[0]
            level = len(self.batches[0]) // self.fifo_width if self.batches else 0
            self.values[self.fifo_level] = level
            self.values[self.fifo_status] = 1 if level else 0

    def read_fifo(self, nbytes):
        batch = self.batches[0] if self.batches else bytearray()
        data = bytes(batch[:nbytes])
        del batch[:nbytes]
        self.count_fifo()
        return data + bytes(nbytes - len(data))

    def scan(self):
        return [self.address]

    def subcommand(self):
        return self.values.get(self.control, 0) | self.values.get(self.control + 1, 0) << 8

    def set(self, blocks):
        for start, text in blocks.items():
            for offset, value in enumerate(bytes.fromhex(text)):
                self.values[int(start, 16) + offset] = value

    def check_address(self, address, addrsize):
        if address != self.address:
            raise OSError("no chip at this address")
        assert addrsize == self.address_bits, "wrong size of a register address"

    def readfrom_mem(self, address, reg, nbytes, *, addrsize=8):
        self.check_address(address, addrsize)
        step = 1 if not self.bit or reg & self.bit else 0
        first = reg & self.mask
        if first == self.fifo:
            return self.read_fifo(nbytes)
        if first == self.control:
            first = self.answers.get(self.subcommand(), first)
        return bytes(self.values.get(first + i * step, 0) for i in range(nbytes))

    def readfrom_mem_into(self, address, reg, buf, *, addrsize=8):
        buf[:] = self.readfrom_mem(address, reg, len(buf), addrsize=addrsize)

    def writeto_mem(self, address, reg, buf, *, addrsize=8):
        self.check_address(address, addrsize)
        for offset, value in enumerate(bytes(buf)):
            target = (reg & self.mask) + offset
            one_shot = self.one_shot
            if (
                target == one_shot.get("register")
                and value & one_shot["mask"] == one_shot["value"]
            ):
                value = value & ~one_shot["mask"] | one_shot.get("then", 0)
            self.values[self.writes_to.get(target, target)] = value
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


class Events:
    """The calls that the driver makes to the callbacks of a case."""

    def __init__(self):
        self.calls = []

    def callback(self, name):
        return lambda *args: self.calls.append(" ".join([name, *map(str, args)]))

    def take(self):
        text = ", ".join(self.calls)
        self.calls.clear()
        return text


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
    chip = RegisterChip(data, case.get("effects", {}), case.get("fifo", ()))
    events = Events()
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
                    arguments = driver.get("arguments", dict)()
                    return getattr(module, driver["class"])(chip, **arguments)

                if step.get("expect") == "error":
                    check(step, begin, driver["fields"], data["tolerance"])
                else:
                    device = begin()
            elif step["call"] == "events":
                check(step, events.take, driver["fields"], data["tolerance"])
            else:
                method = getattr(device, step["call"])
                args = dict(step.get("args", {}))
                if "callback" in args:
                    args["callback"] = events.callback(args["callback"])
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
