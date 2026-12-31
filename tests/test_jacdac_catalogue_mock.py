"""The Jacdac drivers against the Jacdac catalogue.

The drivers of lib/jacdac copy by hand what the catalogue of
https://github.com/microsoft/jacdac states: the class of each service, the
addresses of its registers, commands and events, the format of their bytes, and
the product identifiers of the modules. These tests compare the copies with
tests/golden/jacdac_catalogue.json, the part of the catalogue the drivers use,
pinned by scripts/jacdac_catalogue.py (no network here).

Each public method of a service class is called on a bus that records what it
asks: nothing is read from the source text, so a driver may be written freely.
Where the library differs from the catalogue on purpose, the difference is in
one of the tables below, with its reason. A difference that is not there fails.
"""

import ast
import importlib.util
import inspect
import json
import math
import re
import sys
import textwrap
from pathlib import Path

import pytest

from tests.fake_machine.jacdac_line import LIB as JACDAC_LIB
from tests.fake_machine.jacdac_line import cleanup_jacdac, load_jacdac

_spec = importlib.util.spec_from_file_location(
    "jacdac_catalogue", Path(__file__).resolve().parent.parent / "scripts" / "jacdac_catalogue.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib" / "jacdac"
CATALOGUE = json.loads((ROOT / "tests" / "golden" / "jacdac_catalogue.json").read_text())
SERVICES = {service["classIdentifier"]: service for service in CATALOGUE["services"]}
REGISTER = ("ro", "rw", "const")
KINDS = {"get": REGISTER, "set": ("rw",), "command": ("command",)}
CONTROL = 0


def _percent(value):
    return value * 100


# --- Differences from the catalogue, on purpose -----------------------------

# What a reading method gives, from the value the catalogue describes, when it
# is not that value: (service class, method) -> (function, reason).
READINGS = {
    ("PotentiometerService", "position"): (_percent, "percent, not a ratio"),
    ("LightLevelService", "light_level"): (_percent, "percent, not a ratio"),
    ("SoilMoistureService", "moisture"): (_percent, "percent, not a ratio"),
    ("ReflectedLightService", "brightness"): (_percent, "percent, not a ratio"),
    ("MagneticFieldLevelService", "strength"): (
        lambda v: abs(v) * 100,
        "percent, and no sign: the pole of the magnet is not told",
    ),
    ("DistanceService", "distance"): (_percent, "centimetres, not metres"),
    ("AccelerometerService", "forces"): (
        lambda v: (-v[1], v[0], -v[2]),
        "the chip is turned on the KittenBot module: axes of a module held with its text readable",
    ),
    ("LedStripService", "num_pixels"): (
        lambda v: min(75, v),
        "a strip is driven in one frame: 75 pixels at most",
    ),
    ("LedService", "num_pixels"): (
        lambda v: min(64, v),
        "a ring is driven in one frame: 64 pixels at most, as in the Arduino library",
    ),
}

# The packet a method uses, when it does not bear its name (`position` reads
# the register position, `set_angle` writes angle, `is_active` reads active).
PACKETS = {
    ("LedStripService", "length"): "num_pixels",
    ("LedStripService", "set_pixels"): "run",  # a small light program, not a register
}

# Reading methods that accept a reply shorter than the format of the catalogue.
SHORT_REPLIES = {}

# The gestures of the accelerometer, catalogue name -> library name: the chip is
# turned a quarter turn and upside down on the KittenBot module.
GESTURES = {
    "tilt_up": "tilt_left",
    "tilt_down": "tilt_right",
    "tilt_left": "tilt_down",
    "tilt_right": "tilt_up",
    "face_up": "face_down",
    "face_down": "face_up",
    "freefall": "freefall",
    "shake": "shake",
    "force_2g": "2g",
    "force_3g": "3g",
    "force_6g": "6g",
    "force_8g": "8g",
}

# Product identifier -> name in the catalogue, when devices() gives another one.
NAMES = {
    837852806: "Haptic Output",  # "Haptic": the name of the class
    946180442: "JM RGB-Ring",  # the Microsoft Research ring, shown as the one of the kit
    943529908: "Breakout Board + Relay + Pump",  # devices() keeps the name printed on the board
    873600795: "Breakout Board + Relay + Pump",
}

# Products that several classes drive, one per kind of output: Servo and Relay.
BOARDS = {943529908, 873600795}

# Product identifier -> the service classes of the module, when they are not
# those of the catalogue. The Microsoft Research ring is described there with
# the service of a strip (ledstrip); the one of the bench was driven as a ring
# (led), and devices() names it so (design of 2026-12-15). To be confirmed on
# the module.
MODULE_SERVICES = {
    946180442: (0x1609D4F0,),
}

# Registers the library writes that the catalogue does not give to the service.
# 0x001 is "intensity" in the Jacdac system registers: the sensors of the
# KittenBot kit B sleep until it is written, although their services do not
# declare it.
WAKE_REGISTER = 0x001


# --- The library, loaded once ------------------------------------------------


def _load():
    jd = load_jacdac()
    modules = [
        getattr(jd, name)
        for path in sorted(JACDAC_LIB.glob("jacdac_*.py"))
        if not path.stem.startswith("jacdac_port_")  # a port may need the modules of its board
        for name, value in list(vars(__import__(path.stem)).items())
        if isinstance(value, type) and "jacdac_" + name.lower() == path.stem
        if issubclass(value, jd.Module)
    ]
    names = dict(jd.devices.__globals__["_NAMES"])
    services = []
    for name, module in sorted(sys.modules.items()):
        if not name.startswith("jacdac_"):
            continue
        services.extend(
            value
            for value in vars(module).values()
            if isinstance(value, type)
            and issubclass(value, jd.Service)
            and value.__module__ == name
        )
    sensor = sys.modules["jacdac_sensor"]
    set_kind = inspect.signature(jd.Bus.set).parameters["kind"].default
    cleanup_jacdac()
    return jd, modules, services, names, sensor, set_kind


JD, MODULES, SERVICE_CLASSES, PRODUCTS, SENSOR, SET_KIND = _load()
METHODS = [
    (cls, name)
    for cls in SERVICE_CLASSES
    for name, value in vars(cls).items()
    if inspect.isfunction(value) and not name.startswith("_")
]


def _id(value):
    if isinstance(value, tuple):
        return "{}.{}".format(value[0].__name__, value[1])
    return getattr(value, "__name__", str(value))


def _key(method):
    return (method[0].__name__, method[1])


def _packet_name(method):
    """The name of the packet a method is expected to use."""
    name = method[1]
    for prefix in ("set_", "is_"):
        if name.startswith(prefix):
            name = name[len(prefix) :]
    return PACKETS.get(_key(method), name)


# --- Reading the catalogue ---------------------------------------------------

_NUMBER = re.compile(r"^([ui])(\d+)(?:\.(\d+))?$")


def packet(class_id, kinds, identifier):
    """The packet of a service with this address, among these kinds, or None."""
    for candidate in SERVICES[class_id]["packets"]:
        if candidate["kind"] in kinds and candidate["identifier"] == identifier:
            return candidate
    return None


def layout(pack_format):
    """(fields, repeated fields, free) of a pack format of the catalogue.

    A field is (signed, bytes, fractional bits). `free` is True when the format
    holds something else than numbers (bytes, a string): its size is not fixed.
    """
    fields, repeated, free = [], [], False
    current = fields
    for token in (pack_format or "").split():
        if token == "r:":
            current = repeated
            continue
        number = _NUMBER.match(token)
        if number is None:
            free = True
            continue
        bits = int(number[2]) + int(number[3] or 0)
        current.append((number[1] == "i", bits // 8, int(number[3] or 0)))
    return fields, repeated, free


def fits(pack_format, size):
    """True if a payload of this size may have this format."""
    fields, repeated, free = layout(pack_format)
    fixed = sum(field[1] for field in fields)
    if free:
        return size >= fixed
    if repeated:
        return size >= fixed and (size - fixed) % sum(field[1] for field in repeated) == 0
    return size == fixed


def samples(fields):
    """A few raw values for each field: the ends, the middle, and small ones that differ."""
    rows = []
    for i, (signed, size, _) in enumerate(fields):
        bits = 8 * size
        if signed:
            rows.append((2 ** (bits - 1) - 1, -(2 ** (bits - 1)), 3 * (i + 1), -5 * (i + 2)))
        else:
            rows.append((2**bits - 1, 2 ** (bits - 1), i + 1, 0))
    return list(zip(*rows))


def encode(fields, raws):
    return b"".join(
        raw.to_bytes(size, "little", signed=signed) for (signed, size, _), raw in zip(fields, raws)
    )


# --- Calling a service on a recording bus -----------------------------------


class Recorder:
    """A bus that records what a service asks, and answers `reply` to a get."""

    def __init__(self, reply=None):
        self.reply = reply
        self.calls = []  # (get, set or command, address, payload)

    def get(self, device, index, reg, *args, **kwargs):
        self.calls.append(("get", reg, None))
        return self.reply

    def set(self, device, index, reg, payload, timeout_ms=30, retries=2, kind=None, again=None):
        # A set of another kind is a command that is acknowledged.
        what = "set" if kind in (None, SET_KIND) else "command"
        self.calls.append((what, reg, bytes(payload)))
        return True

    def command(self, device, index, command, payload=b""):
        self.calls.append(("command", command, bytes(payload)))


def _argument(annotation):
    if annotation is bool:
        return True
    if annotation is int:
        return 1
    if annotation is float:
        return 1.0
    return b"\x01\x02\x03"  # bytes | bytearray


def call(method, reply=None):
    """(result, calls) of a service method called with plain arguments."""
    cls, name = method
    bus = Recorder(reply)
    function = getattr(cls(bus, None, 1), name)
    parameters = inspect.signature(function).parameters.values()
    result = function(*(_argument(p.annotation) for p in parameters))
    return result, bus.calls


def same(a, b):
    """Equal, nan being equal to nan."""
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return a == b


# --- The pinned excerpt ------------------------------------------------------


def test_excerpt_names_its_source_mock():
    source = CATALOGUE["source"]
    assert source["repository"] == "https://github.com/microsoft/jacdac"
    assert re.fullmatch(r"[0-9a-f]{40}", source["commit"])
    assert set(source["sha256"]) == {"dist/services.json", "dist/devices.json"}
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in source["sha256"].values())


def test_excerpt_is_what_the_script_keeps_mock():
    """Not edited by hand, and nothing the drivers no longer use."""
    again = script.excerpt(
        CATALOGUE["services"],
        CATALOGUE["devices"],
        script.service_classes(),
        script.product_identifiers(),
        CATALOGUE["source"],
    )
    assert again == CATALOGUE, "run scripts/jacdac_catalogue.py --commit {}".format(
        CATALOGUE["source"]["commit"]
    )


def test_script_finds_the_library_mock():
    assert script.service_classes() == {CONTROL} | {cls.CLASS for cls in SERVICE_CLASSES}
    assert script.product_identifiers() == set(PRODUCTS)


# --- The services ------------------------------------------------------------


@pytest.mark.parametrize("cls", SERVICE_CLASSES, ids=_id)
def test_service_class_is_in_the_catalogue_mock(cls):
    assert cls.CLASS in SERVICES, "{}: no service 0x{:08X} in the catalogue".format(
        cls.__name__, cls.CLASS
    )


@pytest.mark.parametrize("method", METHODS, ids=_id)
def test_addresses_and_sizes_mock(method):
    cls, name = method
    assert cls.CLASS in SERVICES
    _, calls = call(method)
    assert calls, "{}.{} asks the bus nothing: the test cannot check it".format(cls.__name__, name)
    service = SERVICES[cls.CLASS]["shortId"]
    for what, address, payload in calls:
        found = packet(cls.CLASS, KINDS[what], address)
        assert found is not None, "{}.{}: {} 0x{:X} is not a {} of the service {}".format(
            cls.__name__, name, what, address, " or ".join(KINDS[what]), service
        )
        assert found["name"] == _packet_name(method), "{}.{} uses {} 0x{:X}, which is {}".format(
            cls.__name__, name, what, address, found["name"]
        )
        if payload is not None:
            assert fits(found["packFormat"], len(payload)), (
                "{}.{}: {} bytes written to {} ({})".format(
                    cls.__name__, name, len(payload), found["name"], found["packFormat"]
                )
            )


def _reading(method):
    """The packet a reading method reads, or None if it is not one."""
    if method[0].CLASS not in SERVICES:
        return None  # told by test_service_class_is_in_the_catalogue_mock
    try:
        _, calls = call(method)
    except Exception:  # noqa: BLE001 (told by test_addresses_and_sizes_mock)
        return None
    if len(calls) != 1 or calls[0][0] != "get":
        return None
    return packet(method[0].CLASS, REGISTER, calls[0][1])


READING_METHODS = [method for method in METHODS if _reading(method) is not None]


def _expected(method, found, raws, result):
    fields = layout(found["packFormat"])[0]
    values = tuple(raw / 2**shift if shift else raw for (_, _, shift), raw in zip(fields, raws))
    value = values[0] if len(values) == 1 else values
    enum = SERVICES[method[0].CLASS].get("enums", {}).get(found["fields"][0].get("type"))
    if enum is not None and isinstance(result, str):
        names = {number: member.upper() for member, number in enum["members"].items()}
        return names.get(value, "")
    if _key(method) in READINGS:
        value = READINGS[_key(method)][0](value)
    return bool(value) if isinstance(result, bool) else value


@pytest.mark.parametrize("method", READING_METHODS, ids=_id)
def test_readings_follow_the_format_mock(method):
    """A reading is decoded as the catalogue says: size, sign, fractional bits, order.

    The library counts a full scale as 65535 (or 32767), the catalogue as 65536
    (or 32768): 100 % can be reached. Hence the tolerance.
    """
    found = _reading(method)
    fields, repeated, free = layout(found["packFormat"])
    assert fields and not repeated and not free, "{}: format {} is not checked".format(
        _id(method), found["packFormat"]
    )
    for raws in samples(fields):
        result, _ = call(method, encode(fields, raws))
        expected = _expected(method, found, raws, result)
        message = "{} of {} ({}): raw {}".format(
            _id(method), found["name"], found["packFormat"], raws
        )
        if isinstance(expected, (float, tuple)):
            assert result == pytest.approx(expected, rel=1e-4, abs=1e-9), message
        else:
            assert result == expected, message


@pytest.mark.parametrize("method", READING_METHODS, ids=_id)
def test_short_reply_is_no_reading_mock(method):
    found = _reading(method)
    size = sum(field[1] for field in layout(found["packFormat"])[0])
    nothing, _ = call(method)
    short, _ = call(method, b"\xff" * (size - 1))
    if _key(method) in SHORT_REPLIES:
        assert not same(short, nothing), "{} no longer accepts a short reply".format(_id(method))
    else:
        assert same(short, nothing), "{}: {} bytes of {} ({}) give {}".format(
            _id(method), size - 1, found["name"], found["packFormat"], short
        )


# --- The events --------------------------------------------------------------


def _events(module):
    """The events of the services of a module class: code -> name."""
    return {
        p["identifier"]: p["name"]
        for service in module._SERVICES
        for p in SERVICES[service.CLASS]["packets"]
        if p["kind"] == "event"
    }


def _compared_codes(function):
    """The numbers `code` is compared with in an event handler."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    codes = [
        node.comparators[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Compare)
        and isinstance(node.left, ast.Name)
        and node.left.id == "code"
        and isinstance(node.comparators[0], ast.Constant)
    ]
    return codes


LISTENERS = [module for module in MODULES if hasattr(module, "_event")]


@pytest.mark.parametrize("module", LISTENERS, ids=_id)
def test_event_codes_mock(module):
    if module.__name__ == "Accelerometer":
        first = module._event.__globals__["_FIRST"]
        codes = list(range(first, first + len(module.GESTURES)))
    else:
        codes = _compared_codes(module._event)
    assert codes, "{}._event compares the code with no number: the test cannot check it".format(
        module.__name__
    )
    events = _events(module)
    for code in codes:
        assert code in events, "{}: no event 0x{:X} in its services".format(module.__name__, code)


def test_accelerometer_gestures_mock():
    accelerometer = next(m for m in MODULES if m.__name__ == "Accelerometer")
    first = accelerometer._event.__globals__["_FIRST"]
    events = _events(accelerometer)
    assert set(events.values()) - {"status_code_changed"} == set(GESTURES)
    told = {events[first + i]: gesture for i, gesture in enumerate(accelerometer.GESTURES)}
    assert told == GESTURES


def test_power_overload_mock():
    power = next(m for m in MODULES if m.__name__ == "PowerModule")
    members = SERVICES[power._SERVICES[0].CLASS]["enums"]["PowerStatus"]["members"]
    assert power._event.__globals__["_OVERLOAD"] == members["Overload"]


# --- The sensors that sleep, and the control service -------------------------

SENSOR_SERVICES = sorted(
    {
        service
        for module in MODULES
        if issubclass(module, SENSOR.SensorModule)
        for service in module._SERVICES
    },
    key=lambda service: service.__name__,
)


@pytest.mark.parametrize("cls", SENSOR_SERVICES, ids=_id)
def test_sensor_registers_mock(cls):
    status = packet(cls.CLASS, REGISTER, SENSOR._STATUS)
    assert status is not None and status["name"] == "status_code"
    assert SENSOR._GET_READING & 0xF000 == 0x1000  # a get
    assert packet(cls.CLASS, ("ro",), SENSOR._GET_READING & 0xFFF) is not None
    assert SENSOR._INTENSITY == WAKE_REGISTER
    assert packet(cls.CLASS, REGISTER, WAKE_REGISTER) is None, (
        "the catalogue now gives register 0x001 to {}: WAKE_REGISTER is no difference".format(
            SERVICES[cls.CLASS]["shortId"]
        )
    )


def _control_calls():
    """(file, method, address) of the calls that name CONTROL then a number."""
    calls = []
    for source in sorted(LIB.glob("jacdac*.py")):
        for node in ast.walk(ast.parse(source.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            for service, address in zip(node.args, node.args[1:]):
                if (
                    isinstance(service, ast.Name)
                    and service.id == "CONTROL"
                    and isinstance(address, ast.Constant)
                ):
                    calls.append((source.name, node.func.attr, address.value))
    return calls


def test_control_service_mock():
    calls = _control_calls()
    assert ("jacdac_devices.py", "get", 0x181) in calls  # the test still sees them
    assert ("jacdac.py", "command", 0x81) in calls
    assert ("jacdac.py", "broadcast", 0x0000) in calls
    assert JD.CONTROL == CONTROL
    kinds = dict(KINDS, broadcast=("command",))  # a command to every device
    for name, what, address in calls:
        assert packet(CONTROL, kinds[what], address) is not None, (
            "{}: {} 0x{:X} is not in the control service".format(name, what, address)
        )
    assert packet(CONTROL, REGISTER, 0x181)["name"] == "product_identifier"


# --- The modules -------------------------------------------------------------


def _device(product):
    for device in CATALOGUE["devices"]:
        if product in device["productIdentifiers"]:
            return device
    return None


def _classes(module):
    return {service.CLASS for service in module._SERVICES}


def _services(product):
    """The service classes of a product: those of the catalogue, but for MODULE_SERVICES."""
    return set(MODULE_SERVICES.get(product, _device(product)["services"]))


@pytest.mark.parametrize("product", sorted(PRODUCTS))
def test_product_is_in_the_catalogue_mock(product):
    device = _device(product)
    assert device is not None, "{} ({}) is not a product of the catalogue".format(
        product, PRODUCTS[product]
    )
    if product in NAMES:
        assert device["name"] == NAMES[product]
        assert PRODUCTS[product] != NAMES[product], "{}: NAMES is no difference".format(product)
    else:
        assert PRODUCTS[product] == device["name"]


@pytest.mark.parametrize("product", sorted(PRODUCTS))
def test_a_class_drives_the_product_mock(product):
    """One class of the library asks for exactly the services of the module.

    A board of BOARDS has one class for each of its services instead.
    """
    device = _device(product)
    assert device is not None
    services = _services(product)
    if product in MODULE_SERVICES:
        assert services != set(device["services"]), "{}: MODULE_SERVICES is no difference".format(
            product
        )
    wanted = [{service} for service in services] if product in BOARDS else [services]
    assert all(any(_classes(module) == w for module in MODULES) for w in wanted), (
        "{}: no class for the services {}".format(
            device["name"], sorted(SERVICES[c]["shortId"] for c in services)
        )
    )


@pytest.mark.parametrize("module", MODULES, ids=_id)
def test_a_product_is_named_for_the_class_mock(module):
    assert any(
        _device(product) is not None and _services(product) == _classes(module)
        for product in PRODUCTS
    )


# --- The tables of differences are still about the library -------------------


def test_differences_name_methods_mock():
    known = {_key(method) for method in READING_METHODS}
    assert set(READINGS) <= known
    assert set(SHORT_REPLIES) <= known
    assert set(PACKETS) <= {_key(method) for method in METHODS}
    assert set(NAMES) <= set(PRODUCTS)
    assert set(PRODUCTS) >= BOARDS
    assert set(MODULE_SERVICES) <= set(PRODUCTS)
