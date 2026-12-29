# Base of the sensors of the KittenBot Jacdac kit B. They sleep after a power-up:
# asleep, a sensor answers zeros or nothing, and tells no event. It is woken
# before its first use, and again after a reset. Also for the sensors of the
# Climate Action Kit, which may sleep: a sensor without a status is ready.
from jacdac import Module, sleep_ms, ticks_diff, ticks_ms

_INTENSITY = 0x001  # 1: measure, 0: sleep
_SET_INTENSITY = 0x2001
_STATUS = 0x103  # 0: ready, 1: initializing, 3: sleeping
_GET_READING = 0x1101
_WAKE_MS = 500  # 175 ms at most seen on the kit
_SETTLE_MS = 200  # the first forces are too small, and ready may be told too early


class SensorModule(Module):
    _awake = 255  # how many services measure, from the first: all until one tells otherwise

    def _measures(self, index=0):
        """False too while the sensor tells it is not ready: its reading, often 0, is no measure."""
        return self._bind() and index < self._awake

    def _configure(self):
        start = ticks_ms()
        for service in self._services:
            service._AGAIN = (_SET_INTENSITY, None)  # woken by the bus too, if it restarts
            if not service.set(_INTENSITY, b"\x01"):
                return False
        for i, service in enumerate(self._services):
            while True:
                status = service.get(_STATUS)
                if not status or status[0] == 0:
                    break
                if ticks_diff(ticks_ms(), start) > _WAKE_MS:
                    self._awake = i  # the next ones are not asked
                    return False  # tried again at the next call
                # The Env Sensor stays "initializing" until a reading is asked: the answer is dropped.
                service.command(_GET_READING)
                sleep_ms(20)
        self._awake = 255
        sleep_ms(max(20, _SETTLE_MS - ticks_diff(ticks_ms(), start)))
        return True
