# Base of the sensors of the KittenBot Jacdac kit B. They sleep after a power-up:
# asleep, a sensor answers zeros or nothing, and tells no event. It is woken
# before its first use, and again after a reset. Also for the sensors of the
# Climate Action Kit, which may sleep: a sensor without a status is ready.
from jacdac import NAN, Module, get_bus, sleep_ms, ticks_diff, ticks_ms

_INTENSITY = 0x001  # 1: measure, 0: sleep
_SET_INTENSITY = 0x2001
_STATUS = 0x103  # 0: ready, 1: initializing, 3: sleeping
_GET_READING = 0x1101
_WAKE_MS = 500  # 175 ms at most seen on the kit
_SETTLE_MS = 200  # the first forces are too small, and ready may be told too early
_ZEROS = (0, (0, 0, 0))


class SensorModule(Module):
    _awake = 255  # how many services measure, from the first: all until one tells otherwise
    _told = False  # the sensor tells its status
    _woken = None  # id of the module woken by a reading, before the announce of its restart

    def _measures(self, index=0):
        """False too while the sensor tells it is not ready: its reading, often 0, is no measure."""
        return self._bind() and index < self._awake

    def _value(self, name, index=0):
        """What the method `name` of the service reads: NAN while the sensor sleeps.

        For a sensor that measures (_measures()). Its zero may be the one of a sensor that
        restarted, before its announce: it is woken here then.
        """
        value = getattr(self._services[index], name)()
        if value not in _ZEROS or not self._told:
            return value
        status = self._services[index].get(_STATUS)
        if status and status[0] == 0:
            return value  # a true zero
        if status:
            self._awake = 0  # until its status is asked again
            if self._configured:
                self._configured = False
                for service in self._services:  # events counted from 1 again
                    get_bus()._counters.pop((service._device.id, service._index), None)
                if self._measures(index):
                    self._woken = self._device.id
                    return getattr(self._services[index], name)()
        return NAN

    def _reading(self, name, index=0):
        return self._value(name, index) if self._measures(index) else NAN

    def _configure(self):
        woken, self._woken = self._woken, None
        if woken == self._device.id:  # the announce of the restart: awake already?
            for service in self._services:
                if (service.get(_STATUS) or b"\x01")[0]:
                    break
            else:
                return True
        self._told = type(self)._told  # perhaps another module
        start = ticks_ms()
        for service in self._services:
            service._AGAIN = (_SET_INTENSITY, None)  # woken by the bus too, if it restarts
            if not service.set(_INTENSITY, b"\x01"):
                return False
        for i, service in enumerate(self._services):
            while True:
                status = service.get(_STATUS)
                if status:
                    self._told = True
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
