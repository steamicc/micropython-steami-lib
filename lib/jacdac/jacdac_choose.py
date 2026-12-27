# choose(): bind a button or a slider object to the module the student touches.
# Loaded only by `KeycapButton.choose()`, `RotaryButton.choose()` and `Slider.choose()`.
from jacdac import _say, get_bus, sleep_ms, ticks_diff, ticks_ms  # one clock with the bus

_BUTTON = 0x1473A263
_MOVES = {0x10FA29C9: 1, 0x1F274746: 6554}  # reading change that is a gesture: a click, 10 %
_REMIND_MS = 5000
_STEP_MS = 100
_numbers = {}  # class -> number of its last chosen object (-1, -2...)


def _reading(bus, device, index):
    reply = bus.get(device, index, 0x101)
    return int.from_bytes(reply, "little") if reply else None


def _watch(bus, cls, device, picked):
    """Listen to the button of `device`: its key, the readings to compare later, and it."""
    key = None
    first = []
    for service in cls._SERVICES:
        index = device.index_of(service.CLASS)
        if service.CLASS == _BUTTON:

            def pressed(code, payload, device=device):
                if code == 0x01:
                    picked.append(device)

            key = (device.id, index, pressed)
            bus.subscribe(*key)
        else:
            first.append([index, _MOVES[service.CLASS], _reading(bus, device, index)])
    return [key, first, device]


def _moved(bus, device, first):
    for watch in first:
        value = _reading(bus, device, watch[0])
        if watch[2] is None:
            watch[2] = value
        elif value is not None and abs(value - watch[2]) >= watch[1]:
            return True
    return False


def choose(cls: "JacdacModuleClass", text: str, timeout_ms: int | None = None) -> "Module":
    bus = get_bus()
    print(text)  # noqa: T201 (the sentence the program gives)
    number = _numbers.get(cls, 0) - 1
    _numbers[cls] = number
    module = cls(number)
    module._bound_once = True  # never a pick by number, no J02
    watched = {}  # device id -> [button key, readings to compare, Device read]
    picked = []
    chosen = None
    start = quiet = ticks_ms()
    try:
        while not picked:
            bus.poll()
            now = ticks_ms()
            free = [
                d for d in bus.devices() if module._match(d) and d.id not in bus._holders.values()
            ]
            if free:
                quiet = now
            elif ticks_diff(now, quiet) >= _REMIND_MS:
                quiet = now
                _say(cls._NAME, "no free one on the Jacdac bus", "J04")
            for device in free:
                seen = watched.get(device.id)
                if seen is None:
                    watched[device.id] = _watch(bus, cls, device, picked)
                elif seen[2] is not device:
                    seen[2] = device  # restarted: counted from 0 again, which is no gesture
                    for watch in seen[1]:
                        watch[2] = None
                elif _moved(bus, device, seen[1]) and bus._devices.get(device.id) is device:
                    picked.append(device)  # not one that restarted while it was read
            if picked or (timeout_ms is not None and ticks_diff(now, start) >= timeout_ms):
                break
            sleep_ms(_STEP_MS)
        if picked:
            chosen = picked[0].id
    finally:  # also on Ctrl-C
        # Not the key of the chosen device yet: its event counter goes with its last
        # listener, and it drops the late repeats of the choosing press.
        for key, _, _ in watched.values():
            if key is not None and key[0] != chosen:
                bus.unsubscribe(*key)
    if chosen is None:
        module._match = lambda device: False  # timed out: stays missing
        return module
    bus._holders[cls, number] = chosen
    module._chosen = True
    try:
        module._bind()
    finally:  # the object listens now, and keeps the counter
        key = watched[chosen][0]
        if key is not None:
            bus.unsubscribe(*key)
    return module
