"""Behaviour of a Jacdac kit module, shared by the PC fake line and the board.

Runs on CPython and MicroPython. The model turns a received packet into the
packets to answer and holds the state; it does not build frames.
"""

import struct

BUTTON = 0x1473A263
ENCODER = 0x10FA29C9
# Read on the kit: status light 0x10, acks 0x100 and broadcast 0x200 supported.
ANNOUNCE_FLAGS = 0x0310

# Registers shared by the services: (index, register) keys are built by _sensor.
INTENSITY = 0x001
STREAMING_SAMPLES = 0x003
READING = 0x101
STATUS = 0x103
READY, INITIALIZING, SLEEPING = b"\x00\x00\x00\x00", b"\x01\x00\x00\x00", b"\x03\x00\x00\x00"


def _sensor(index, reading, extra=()):
    """The registers a sensor service of the kit answers, reading included."""
    registers = {
        (index, STREAMING_SAMPLES): b"\x00",
        (index, 0x004): b"\x64\x00\x00\x00",  # streaming_interval, 100 ms
        (index, READING): reading,
    }
    for reg, value in extra:
        registers[(index, reg)] = value
    return registers


_BUTTON_EXTRA = ((0x180, b"\x00"),)  # analog: no
_ROTARY = _sensor(1, b"\x00\x00\x00\x00", ((0x180, b"\x14\x00"), (0x181, b"\x01")))  # 20 clicks
_ROTARY.update(_sensor(2, b"\x00\x00", _BUTTON_EXTRA))
_VARIANT_1 = ((0x107, b"\x01"),)


def _sleeper(index, asleep, extra=()):
    """The registers of a sensor that sleeps after a power-up; asleep: its reading then, or None."""
    registers = _sensor(index, asleep, extra)
    if asleep is None:
        del registers[(index, READING)]
    registers[(index, INTENSITY)] = b"\x00"
    registers[(index, STATUS)] = SLEEPING
    return registers


def climate(celsius, percent):
    """The readings of the two services of an Env Sensor."""
    return {
        1: struct.pack("<i", round(celsius * 1024)),
        2: struct.pack("<I", round(percent * 1024)),
    }


def forces(x, y, z):
    """The reading of an Accelerometer, for g in the axes of the library.

    The chip is turned on the module. Read on the kit: flat, components up: raw z = 1; left
    edge down: raw y = 1; bottom edge down: raw x = 1 (z = -1, x = -1 and y = 1 in the library).
    """
    return {1: struct.pack("<3i", *(round(g * 1048576) for g in (y, -x, -z)))}


def ratio(*percents):
    """The readings of a Moisture, a Solar or a Line Sensor, u0.16, one per service."""
    return {i: struct.pack("<H", round(p * 65535 / 100)) for i, p in enumerate(percents, 1)}


def range_cm(cm):
    """The reading of a Sonar or an Ultrasonic Sensor, u16.16 metres."""
    return {1: struct.pack("<I", round(cm * 65536 / 100))}


def acidity(ph):
    """The reading of a pH Sensor, u4.12."""
    return {1: struct.pack("<H", round(ph * 4096))}


# Event codes, named as the library does: the module turns the names with its axes.
GESTURES = {
    "tilt_left": 0x81,
    "tilt_right": 0x82,
    "tilt_down": 0x83,
    "tilt_up": 0x84,
    "face_down": 0x85,
    "face_up": 0x86,
    "freefall": 0x87,
    "3g": 0x88,
    "6g": 0x89,
    "8g": 0x8A,
    "shake": 0x8B,
    "2g": 0x8C,
}
POWER_STATUS = ("disallowed", "powering", "overload", "overprovision")

_ENV = _sleeper(1, None)
_ENV.update(_sleeper(2, None))
_LINE = {}
for _i in (1, 2, 3):
    _LINE.update(_sleeper(_i, b"\x00\x00"))
# The module gives its range and its error as 4, without the scale of the service.
_SONAR_EXTRA = ((0x104, bytes(4)), (0x105, b"\x04\x00\x00\x00"), (0x106, b"\x04\x00\x00\x00"))
_RING = {
    (1, 0x182): b"\x08\x00",
    (1, 0x001): b"\x64",  # brightness, u0.8
    (1, 0x002): bytes(24),
    (1, 0x007): b"\x4b\x00",  # max_power, 75 mA
    (1, 0x107): b"\x02",  # variant
    (1, 0x180): b"\x64",  # actual brightness
}
# The LED Lights start dimmer than the ring of the kit A.
_LIGHTS = dict(_RING)
_LIGHTS[(1, 0x001)] = _LIGHTS[(1, 0x180)] = b"\x0f"
ANGLE, MIN_ANGLE, MAX_ANGLE = 0x002, 0x110, 0x111
_SERVO = {}
for _i in (1, 2):
    _SERVO[(_i, 0x001)] = b"\x00"  # enabled
    _SERVO[(_i, ANGLE)] = bytes(4)
    _SERVO[(_i, MIN_ANGLE)] = bytes(4)
    _SERVO[(_i, MAX_ANGLE)] = b"\x00\x00\xb4\x00"  # 180 degrees, i16.16
# The Breakout Board: three servo outputs that turn to 270 degrees, then the relay of its pump.
_BREAKOUT = {(4, 0x001): b"\x00"}
for _i in (1, 2, 3):
    _BREAKOUT[(_i, 0x001)] = b"\x00"
    _BREAKOUT[(_i, ANGLE)] = bytes(4)
    _BREAKOUT[(_i, MIN_ANGLE)] = bytes(4)
    _BREAKOUT[(_i, MAX_ANGLE)] = b"\x00\x00\x0e\x01"

# The sensors that sleep: the reading they give once awake, and the ms each service takes to
# wake, read on the kit B.
SLEEPERS = {
    "env": (climate(22, 45), {1: 175, 2: 109}),
    "accelerometer": (forces(0, 0, -1), {1: 77}),
    # Climate Action Kit: the sleep was read on the modules, the 100 ms are made up.
    "moisture": (ratio(50), {1: 100}),
    "sonar": (range_cm(50), {1: 100}),
    "line": (ratio(100, 100, 100), {1: 100, 2: 100, 3: 100}),
    # Forward Education too, but not tried: the sleep and the zeros are those of the reference
    # firmware of Microsoft for STM32 (jacdac-c).
    "ph": (acidity(7), {1: 100}),
    # The same assumption: on the bench the real one goes silent (micropython-steami-lib#866).
    "ultrasonic": (range_cm(50), {1: 100}),
}

# Awake, the real Env Sensor still tells "initializing" until a reading is asked or streamed
# (micropython-steami-lib#896). In jacdac-c, the source of these modules, only the services of
# jd_env.c do so: the Accelerometer and the analog sensors take their first reading themselves.
READY_ONCE_ASKED = ("env",)

# kind: (number, service classes, product id, default registers), as read on the kits.
# The variant of the Light Sensor was not read: it has none here. For the strip, only the
# product id was read: its registers hold the defaults of the specification.
KINDS = {
    "keycap": (1, (BUTTON,), 926152985, _sensor(1, b"\x00\x00", _BUTTON_EXTRA)),
    "rotary": (2, (ENCODER, BUTTON), 984959466, _ROTARY),
    "slider": (3, (0x1F274746,), 1054684252, _sensor(1, b"\x00\x00", _VARIANT_1)),
    "light": (4, (0x17DC9A1C,), 1017391393, _sensor(1, b"\x00\x00")),
    "magnet": (5, (0x12FE180F,), 1018441315, _sensor(1, b"\x00\x00", _VARIANT_1)),
    "ring": (6, (0x1609D4F0,), 924243657, _RING),
    "env": (7, (0x1421BAC7, 0x16C810B8), 0x3B86B4D2, _ENV),
    "accelerometer": (8, (0x1F140409,), 0x3D771E1C, _sleeper(1, bytes(12))),
    "relay": (9, (0x183FE656,), 0x317F1A95, {(1, 0x001): b"\x00"}),
    "haptic": (10, (0x183FC4A2,), 0x31F09E86, {}),
    "servo": (11, (0x12FC9103, 0x12FC9103), 0x36BE6512, _SERVO),
    "strip": (
        12,
        (0x126F00E0,),
        0x3D9D8AE4,
        {
            (1, 0x001): b"\x0f",  # brightness, u0.8
            (1, 0x007): b"\xc8\x00",  # max_power, 200 mA
            (1, 0x081): b"\x0f\x00",  # num_pixels
            (1, 0x180): b"\x0f",  # actual brightness
        },
    ),
    # One Power module is two devices on the bus, one per channel: plug two of them.
    "power": (13, (0x1FA4C95A,), 0x3C8BAEF1, {(1, 0x181): b"\x01"}),
    # Climate Action Kit (Forward Education), read on the kit (micropython-steami-lib#883): the
    # Solar Sensor has no status, and the Sonar Sensor asleep gives no reading.
    "moisture": (14, (0x1D4AA3B3,), 870361737, _sleeper(1, b"\x00\x00", ((0x107, b"\x02"),))),
    "solar": (15, (0x17DC9A1C,), 1005257879, _sensor(1, b"\x00\x00", _VARIANT_1)),
    "sonar": (16, (0x141A6B8A,), 926591985, _sleeper(1, None, _SONAR_EXTRA)),
    # Kit B: product id of the catalog; one real reading, nothing else read on the module.
    "ultrasonic": (17, (0x141A6B8A,), 983895657, _sleeper(1, bytes(4))),
    # Climate Action Kit again.
    "dial": (18, (ENCODER, BUTTON), 932148851, _ROTARY),
    "touch": (19, (BUTTON,), 1064434129, _sensor(1, b"\x00\x00", _BUTTON_EXTRA)),
    "lights": (20, (0x1609D4F0,), 1054009247, _LIGHTS),
    "line": (21, (0x126C4CB2,) * 3, 1000568338, _LINE),
    # pH Sensor (Forward Education): service and product id of the catalog.
    "ph": (22, (0x1E9778C5,), 931094303, _sleeper(1, b"\x00\x00")),
    # Breakout Board of the Climate Action Kit, read on the board.
    "breakout": (23, (0x12FC9103,) * 3 + (0x183FE656,), 943529908, _BREAKOUT),
}


class ModuleModel:
    """A module: announces, answers gets, records sets and commands.

    `registers` maps (service index, register) to the bytes a get returns; a
    plain register number means service index 1.
    """

    def __init__(
        self,
        device_id,
        services,
        registers=None,
        restarts=1,
        answers_services=False,
        acks=True,
        product=None,
    ):
        self.id = bytes(device_id)
        self.services = tuple(services)
        self.registers = {}
        for key, value in (registers or {}).items():
            self.registers[key if isinstance(key, tuple) else (1, key)] = value
        if product is not None:
            self.registers[(0, 0x181)] = struct.pack("<I", product)
        self.restarts = restarts
        self.answers_services = answers_services
        self.answers_gets = True
        self.acks = acks
        self.silent = False
        self.ack_after = 0
        self.writes = []
        self.commands = []
        self.counter = 0
        self.last_announce = None
        self.attempts = 0
        self.kind = None
        self.true_readings = {}  # service index -> the reading a sleeping sensor gives once awake
        self.pixels = b""  # what a strip shows
        self.shows = 0  # how many times it was drawn

    def announce_payload(self):
        payload = struct.pack("<HBB", ANNOUNCE_FLAGS | self.restarts & 0x0F, 0, 0)
        for service in self.services:
            payload += struct.pack("<I", service)
        return payload

    def climb(self):
        if self.restarts < 15:
            self.restarts += 1

    def handle(self, flags, device_id, index, command, payload, crc):
        """The packets (index, command, payload) this module answers."""
        out = []
        if not flags & 0x01:
            return out
        if flags & 0x04:
            if device_id[4:] != b"\xaa" * 4:  # no broadcast mark: real modules drop it
                return out
            service_class = struct.unpack("<I", device_id[:4])[0]
            if service_class == 0 and command == 0 and self.answers_services:
                out.append((0, 0x0000, self.announce_payload()))
            return out
        if device_id != self.id or self.silent:
            return out
        kind, reg = command & 0xF000, command & 0x0FFF
        if kind == 0x1000 and (index, reg) in self.registers:
            if self.answers_gets:
                out.append((index, command, self.registers[(index, reg)]))
        elif kind == 0x2000:
            self.attempts += 1
            if self.attempts > self.ack_after:
                self.writes.append((index, reg, payload))
                if (index, reg) in self.registers:  # else acked and dropped, as the kit does
                    if self.kind in ("servo", "breakout") and reg == ANGLE and len(payload) == 4:
                        payload = self._within_limits(index, payload)
                    self.registers[(index, reg)] = payload
                    if self.kind in ("ring", "lights", "strip") and reg == 0x001:
                        self.registers[(1, 0x180)] = payload  # the power cap is not modelled
                if flags & 0x02 and self.acks:
                    out.append((0x3F, crc, b""))
        elif not (self.kind == "strip" and command == 0x0081 and self._draw(payload)):
            self.commands.append((index, command, payload))
        if kind == 0 and flags & 0x02 and self.acks:  # any frame can ask for it
            out.append((0x3F, crc, b""))
        return out

    def _within_limits(self, index, angle):
        """The angle a servo keeps: the one asked, or its nearest limit."""
        low, high = self.registers[(index, MIN_ANGLE)], self.registers[(index, MAX_ANGLE)]
        asked, lowest, highest = (struct.unpack("<i", a)[0] for a in (angle, low, high))
        return struct.pack("<i", min(highest, max(lowest, asked)))

    def _draw(self, program):
        """Run a light program made of one setall and one show; False for any other."""
        size = 3 * program[2] if len(program) > 2 else 0
        if (
            not size
            or len(program) != size + 5  # setall, then show and its duration: nothing else
            or program[:2] != b"\xd0\xc0"
            or program[3 + size] != 0xD5
        ):
            return False
        total = 3 * int.from_bytes(self.registers[(1, 0x081)], "little")
        pattern = bytes(program[3 : 3 + size])
        self.pixels = (pattern * (total // size + 1))[:total]
        self.shows += 1
        return True

    def sleep(self, index):
        self.registers[(index, STATUS)] = SLEEPING
        asleep = KINDS[self.kind][3].get((index, READING))
        if asleep is None:
            self.registers.pop((index, READING), None)
        else:
            self.registers[(index, READING)] = asleep

    def wake(self, index):
        """The service has finished waking: its readings are true from now on."""
        if self.kind not in READY_ONCE_ASKED:
            self.registers[(index, STATUS)] = READY
        self.registers[(index, READING)] = self.true_readings[index]

    def event(self, index, code, payload=b""):
        self.counter = self.counter % 127 + 1
        return (index, 0x8000 | self.counter << 8 | code, payload)


def make_module(kind, device_id):
    _, services, product, registers = KINDS[kind]
    module = ModuleModel(device_id, services, dict(registers), product=product)
    module.kind = kind
    if kind in SLEEPERS:
        module.true_readings = dict(SLEEPERS[kind][0])
    return module
