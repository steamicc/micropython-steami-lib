# Base of the sensors of the KittenBot Jacdac kit B. They sleep after a power-up:
# asleep, a sensor answers zeros or nothing, and tells no event. It is woken
# before its first use, and again after a reset. Also for the sensors of the
# Climate Action Kit, which may sleep: a sensor without a status is ready.
from jacdac import Module, sleep_ms, ticks_diff, ticks_ms

_INTENSITY = 0x001  # 1: measure, 0: sleep
_STATUS = 0x103  # 0: ready, 1: initializing, 3: sleeping
_WAKE_MS = 500  # 175 ms at most seen on the kit
_SETTLE_MS = 200  # the first forces are too small, and ready may be told too early


class SensorModule(Module):
    def _configure(self):
        start = ticks_ms()
        for service in self._services:
            if not service.set(_INTENSITY, b"\x01"):
                return False
        for service in self._services:
            while True:
                status = service.get(_STATUS)
                if not status or status[0] == 0:
                    break
                if ticks_diff(ticks_ms(), start) > _WAKE_MS:
                    return False  # tried again at the next call
                sleep_ms(20)
        sleep_ms(max(20, _SETTLE_MS - ticks_diff(ticks_ms(), start)))
        return True
