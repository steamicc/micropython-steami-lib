# Keycap Button of the KittenBot Jacdac kit A: `from jacdac import KeycapButton`.
# Presses are counted from the button's events by the background listening,
# so a press made while the program sleeps is not lost.
from jacdac import NAN, Module, Service, get_bus

PRESSED = 0.5  # pressure from which the button counts as held


class ButtonService(Service):
    CLASS = 0x1473A263

    def pressure(self) -> float:
        reply = self.get(0x101)  # pressure, u0.16: 0 or 1 on the kit buttons
        if reply is None or len(reply) < 2:
            return NAN
        return (reply[0] | reply[1] << 8) / 65535


class _Presses:
    """The button methods, shared by the Keycap Button and the Rotary Button."""

    _BUTTON = 0  # index of the button service in _SERVICES
    _heard = None  # (device id, service index) the object listens to
    _pressed = False
    _released = False
    _presses = 0
    _chosen = False  # by choose(): the release of that press is not counted

    def _configure(self):
        service = self._services[self._BUTTON]
        key = (service._device.id, service._index)
        # On the same device, keep the event counter, for the late copies of an
        # event. After a restart, the bus forgot it at the announce.
        if key != self._heard:
            self._unbound()
            self._heard = key
        get_bus().subscribe(key[0], key[1], self._event)

    def _unbound(self):
        if self._heard is not None:
            get_bus().unsubscribe(*self._heard)
            self._heard = None

    def _event(self, code, payload):
        if code == 0x01:  # down
            self._chosen = False
            self._pressed = True
            if self._presses < 255:
                self._presses += 1
        elif code == 0x02 and not self._chosen:  # up
            self._released = True

    @classmethod
    def choose(cls, text: str, timeout_ms: int | None = None) -> "KeycapButton | RotaryButton":
        """Wait for a gesture on a free module of the kind, and bind to it."""
        from jacdac_choose import choose

        return choose(cls, text, timeout_ms)

    def is_pressed(self) -> bool:
        return self._bind() and self._services[self._BUTTON].pressure() >= PRESSED

    def was_pressed(self) -> bool:
        self._bind()
        pressed, self._pressed = self._pressed, False
        return pressed

    def was_released(self) -> bool:
        self._bind()
        released, self._released = self._released, False
        return released

    def get_presses(self) -> int:
        self._bind()
        presses, self._presses = self._presses, 0
        return presses


class KeycapButton(_Presses, Module):
    _SERVICES = (ButtonService,)
    _EXCLUDES = (0x10FA29C9,)  # a Rotary Button also has a button service
    _NAME = "Keycap button"
