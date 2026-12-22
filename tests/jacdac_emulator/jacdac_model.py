"""Behaviour of a Jacdac kit module, shared by the PC fake line and the board.

Runs on CPython and MicroPython. The model turns a received packet into the
packets to answer and holds the state; it does not build frames.
"""

import struct

BUTTON = 0x1473A263
# Read on the kit: status light 0x10, acks 0x100 and broadcast 0x200 supported.
ANNOUNCE_FLAGS = 0x0310

# Registers shared by the services: (index, register) keys are built by _sensor.
STREAMING_SAMPLES = 0x003
READING = 0x101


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

# kind: (number, service classes, product id, default registers), as read on the kit A.
# The variant of the Light Sensor was not read: it has none here.
KINDS = {
    "keycap": (1, (BUTTON,), 926152985, _sensor(1, b"\x00\x00", _BUTTON_EXTRA)),
    "rotary": (2, (0x10FA29C9, BUTTON), 984959466, _ROTARY),
    "slider": (3, (0x1F274746,), 1054684252, _sensor(1, b"\x00\x00", _VARIANT_1)),
    "light": (4, (0x17DC9A1C,), 1017391393, _sensor(1, b"\x00\x00")),
    "magnet": (5, (0x12FE180F,), 1018441315, _sensor(1, b"\x00\x00", _VARIANT_1)),
    "ring": (
        6,
        (0x1609D4F0,),
        924243657,
        {
            (1, 0x182): b"\x08\x00",
            (1, 0x001): b"\x64",  # brightness, u0.8
            (1, 0x002): bytes(24),
            (1, 0x007): b"\x4b\x00",  # max_power, 75 mA
            (1, 0x107): b"\x02",  # variant
            (1, 0x180): b"\x64",  # actual brightness
        },
    ),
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
                    self.registers[(index, reg)] = payload
                    if self.kind == "ring" and reg == 0x001:
                        self.registers[(1, 0x180)] = payload  # the power cap is not modelled
                if flags & 0x02 and self.acks:
                    out.append((0x3F, crc, b""))
        else:
            self.commands.append((index, command, payload))
        return out

    def event(self, index, code, payload=b""):
        self.counter = self.counter % 127 + 1
        return (index, 0x8000 | self.counter << 8 | code, payload)


def make_module(kind, device_id):
    _, services, product, registers = KINDS[kind]
    module = ModuleModel(device_id, services, dict(registers), product=product)
    module.kind = kind
    return module
