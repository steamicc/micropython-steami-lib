# Power module of the KittenBot Jacdac kit B: `from jacdac import PowerModule`.
# One Power module is two devices on the bus, one per channel: the object looks
# at all of them. No on() nor off(): a module that feeds the chain alone would
# cut itself too, until its charger is unplugged and plugged in again.
from jacdac import Module, Service, get_bus

_STATUS = ("DISALLOWED", "POWERING", "OVERLOAD", "OVERPROVISION")
_OVERLOAD = 2


class PowerService(Service):
    CLASS = 0x1FA4C95A

    def power_status(self) -> str:
        reply = self.get(0x181)
        return _STATUS[reply[0]] if reply and reply[0] < len(_STATUS) else ""


class PowerModule(Module):
    _SERVICES = (PowerService,)
    _NAME = "Power module"
    _HUNGRY = True  # for the hint on its charger, when no module is heard
    _heard = ()
    _overloaded = False

    def __init__(self) -> None:
        super().__init__(0)

    def _configure(self):
        # (device id, service index) of the channels listened to. Emptied when the
        # bus took the listeners of a channel away: the object subscribes again.
        self._heard = []

    def _unbound(self, forget=False):
        for key in self._heard:
            get_bus().unsubscribe(*key, self, forget)
        if forget:  # release()
            self._overloaded = False

    def _tell_ignored(self, bus):
        pass  # the other devices are the other channels

    def _channels(self):
        """The services of all the channels on the bus, listened to from now on."""
        if not self._bind():
            return []
        bus = get_bus()
        channels = []
        for device in bus.devices():
            index = device.index_of(PowerService.CLASS)
            if index > 0:
                channels.append(PowerService(bus, device, index))
                key = (device.id, index)
                if key not in self._heard:
                    self._heard.append(key)
                    bus.subscribe(device.id, index, self._event, self)
        return channels

    def _event(self, code, payload):
        if code == 0x03 and payload and payload[0] == _OVERLOAD:  # power_status_changed
            self._overloaded = True

    def status(self) -> str:
        found = [channel.power_status() for channel in self._channels()]
        for status in ("OVERLOAD", "POWERING", "OVERPROVISION", "DISALLOWED"):
            if status in found:
                return status
        return ""

    def was_overloaded(self) -> bool:
        self._channels()
        overloaded, self._overloaded = self._overloaded, False
        return overloaded
