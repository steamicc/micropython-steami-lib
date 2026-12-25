# Magnet Sensor of the KittenBot Jacdac kit A: `from jacdac import MagnetSensor`.
# The module tells when a magnet comes and goes; the background listening
# keeps it, so a magnet shown while the program sleeps is not missed.
from jacdac import NAN, Module, Service, get_bus

DETECTED = 20  # percent, before any event: the module says "active" at 19-20 % (bench)


class MagneticFieldLevelService(Service):
    CLASS = 0x12FE180F

    def strength(self) -> float:
        reply = self.get(0x101)  # strength, i1.15: -1 to 1, the sign gives the pole
        if reply is None or len(reply) < 2:
            return NAN
        value = reply[0] | reply[1] << 8
        return abs(value - 0x10000 if value & 0x8000 else value) * 100 / 32767


class MagnetSensor(Module):
    _SERVICES = (MagneticFieldLevelService,)
    _NAME = "Magnet sensor"
    _heard = None  # (device id, service index) the object listens to
    _state = None  # last event: True (active) or False (inactive), None before any
    _came = False

    def _configure(self):
        service = self._services[0]
        key = (service._device.id, service._index)
        if key != self._heard:  # else keep the counter: late copies of an event
            self._unbound()
            self._heard = key
        self._state = None
        get_bus().subscribe(key[0], key[1], self._event)

    def _unbound(self):
        if self._heard is not None:
            get_bus().unsubscribe(*self._heard)
            self._heard = None

    def _event(self, code, payload):
        if code == 0x01:  # active
            self._state = self._came = True
        elif code == 0x02:  # inactive
            self._state = False

    def strength(self) -> float:
        return self._services[0].strength() if self._bind() else NAN

    def is_detected(self) -> bool:
        if not self._bind():
            return False
        if self._state is None:
            return self._services[0].strength() >= DETECTED
        return self._state

    def was_detected(self) -> bool:
        self._bind()
        came, self._came = self._came, False
        return came
