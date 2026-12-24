# Relay of the KittenBot Jacdac kit B: `from jacdac import Relay`.
# The state is read from the module: one that restarts releases its contact, and
# the library does not close it again by itself.
from jacdac import Module, Service


class RelayService(Service):
    CLASS = 0x183FE656

    def set_active(self, active: bool) -> bool:
        return self.set(0x01, b"\x01" if active else b"\x00")

    def is_active(self) -> bool:
        reply = self.get(0x01)
        return bool(reply and reply[0])


class Relay(Module):
    _SERVICES = (RelayService,)
    _NAME = "Relay"
    _HUNGRY = True

    def on(self) -> None:
        if self._bind():
            self._services[0].set_active(True)

    def off(self) -> None:
        if self._bind():
            self._services[0].set_active(False)

    def is_on(self) -> bool:
        return self._bind() and self._services[0].is_active()
