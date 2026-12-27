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

    def asleep(self) -> bool | None:
        """None when the module does not tell its status."""
        status = self.get(0x103)
        return bool(status[0]) if status else None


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
    _heard = None  # (device id, service index) the object listens to
    _seen = 0  # one bit per gesture, in the order of GESTURES
    _woken = False  # by read(), before the announce of the restart came

    def _configure(self):
        service = self._services[0]
        key = (service._device.id, service._index)
        if key != self._heard:  # else keep the counter: late copies of an event
            self._unbound(self._heard)  # from another module: what it told is not for this one
            self._heard = key
            self._woken = False  # another module
        get_bus().subscribe(key[0], key[1], self._event, self)
        woken, self._woken = self._woken, False
        if woken and service.asleep() is False:
            return True
        return super()._configure()

    def _unbound(self, forget=False):
        if self._heard is not None:
            get_bus().unsubscribe(*self._heard, self, forget)
            self._heard = None
        if forget:  # release(), or another module
            self._seen = 0

    def _event(self, code, payload):
        if 0 <= code - _FIRST < len(self.GESTURES):
            self._seen |= 1 << (code - _FIRST)

    def read(self) -> tuple[float, float, float]:
        if not self._measures():
            return (NAN, NAN, NAN)
        forces = self._services[0].forces()
        if any(forces):
            return forces
        asleep = self._services[0].asleep()
        if asleep is False:
            return forces  # three zeros from an awake module: a free fall
        if asleep is None:
            return (NAN, NAN, NAN)
        self._awake = 0  # until its status is asked again
        if self._configured:  # it restarted, its announce is to come
            self._configured = False
            get_bus()._counters.pop(self._heard, None)  # events counted from 1 again
            if self._measures():
                self._woken = True
                forces = self._services[0].forces()
        return forces if any(forces) else (NAN, NAN, NAN)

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
