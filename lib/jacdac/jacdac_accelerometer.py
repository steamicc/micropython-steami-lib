# Accelerometer of the KittenBot Jacdac kit B: `from jacdac import Accelerometer`.
# Not the accelerometer of the board, which is steami.Accelerometer. The module
# tells the gestures; the background listening keeps them, so a shake made while
# the program sleeps is not missed.
#
# The chip is turned a quarter turn and upside down on the module: its axes and
# its gestures are corrected here, for a module held with its text readable, as
# on the micro:bit (flat, components up: z = -1, "face_up"; left edge down:
# x = -1, "tilt_left"; bottom edge down: y = 1, "tilt_up").
from math import sqrt
from struct import unpack

from jacdac import NAN, Service, get_bus
from jacdac_sensor import SensorModule

_FIRST = 0x81  # event code of the first gesture, the others follow in order


class AccelerometerService(Service):
    CLASS = 0x1F140409

    def forces(self) -> tuple[float, float, float]:
        reply = self.get(0x101)  # x, y, z, i12.20 g
        if reply is None or len(reply) < 12:
            return (NAN, NAN, NAN)
        x, y, z = unpack("<3i", reply)
        return (-y / 1048576, x / 1048576, -z / 1048576)


class Accelerometer(SensorModule):
    GESTURES = (  # in the order of the event codes, which name them otherwise
        "tilt_left",
        "tilt_right",
        "tilt_down",
        "tilt_up",
        "face_down",
        "face_up",
        "freefall",
        "3g",
        "6g",
        "8g",
        "shake",
        "2g",
    )
    _SERVICES = (AccelerometerService,)
    _NAME = "Accelerometer module"
    _heard = None  # (device id, service index) of the last module the object listened to
    _seen = 0  # one bit per gesture, in the order of GESTURES
    _told = True  # zeros without a status are never forces

    def _configure(self):
        service = self._services[0]
        key = (service._device.id, service._index)
        if key != self._heard:  # another module: what the last one told is not for this one
            self._unbound(True)
            self._heard = key
        get_bus().subscribe(key[0], key[1], self._event, self)
        return super()._configure()

    def _unbound(self, forget=False):
        if self._heard:  # kept: the module may be plugged back
            get_bus().unsubscribe(*self._heard, self, forget)
        if forget:  # release(), or another module
            self._seen = 0

    def _event(self, code, payload):
        if 0 <= code - _FIRST < len(self.GESTURES):
            self._seen |= 1 << (code - _FIRST)

    def read(self) -> tuple[float, float, float]:
        forces = self._reading("forces")
        # Three zeros from an awake module are a free fall.
        return forces if isinstance(forces, tuple) else (NAN, NAN, NAN)

    def x(self) -> float:
        return self.read()[0]

    def y(self) -> float:
        return self.read()[1]

    def z(self) -> float:
        return self.read()[2]

    def strength(self) -> float:
        x, y, z = self.read()
        return sqrt(x * x + y * y + z * z)

    def was_gesture(self, name: str) -> bool:
        if name not in self.GESTURES:
            raise ValueError("unknown gesture: {}".format(name))
        bit = 1 << self.GESTURES.index(name)
        self._bind()
        if not self._seen & bit:
            return False
        self._seen &= ~bit
        return True
