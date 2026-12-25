# Jacdac client for the STeaMi board: the kit modules on the Jacdac connector.
# Frames, bus, and the Service and Module bases; each module class lives in
# its own file (jacdac_<module>.py), loaded on first use.
from time import sleep_ms, sleep_us, ticks_diff, ticks_ms

from machine import Pin, disable_irq, enable_irq, mem32
from micropython import const

CMD_FLAG = const(0x01)
_ACK_FLAG = const(0x02)
_CLASS_FLAG = const(0x04)
CONTROL = const(0)
_BROADCAST = const(0x3D)
_ACK_INDEX = const(0x3F)
_GET = const(0x1000)
_SET = const(0x2000)
NAN = float("nan")
_POWER = const(0x1FA4C95A)
DISCOVERY_MS = const(600)  # KittenBot modules ignore the announce request (bench)
GONE_MS = const(2000)
_MARK = b"\xaa\xaa\xaa\xaa"  # broadcast mark of the device id (jacdac-c)
_MAX_SIZE = const(240)
_KEEP = const(512)
_CHECK_MS = const(200)
_FRESH_MS = const(50)  # a get reuses a younger reply: 20 GET/s per register at most
_ANNOUNCE_MS = const(500)
_TICK_MS = const(50)  # background poll period: 4.9 % CPU with 6 modules (20 ms: 5.6 %)


def _say(who, detail, code):
    print("[STeaMi] {}: {} ({})".format(who, detail, code))  # noqa: T201 (coded messages)


try:
    from jacdac_native import crc16, frame_end, pause, send_bytes

    NATIVE = True
except (ImportError, ValueError) as error:
    NATIVE = False
    if isinstance(error, ValueError):
        # A .mpy file built for another firmware: the plain-Python versions run.
        _say("Jacdac", "native code not loadable, update the firmware for speed", "J03")

    def crc16(buf: bytes | bytearray, start: int, end: int) -> int:
        c = 0xFFFF
        for i in range(start, end):
            c ^= buf[i] << 8
            for _ in range(8):
                c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        return c

    def frame_end(buf: bytes | bytearray, start: int, n: int) -> int:
        if start + 12 > n:
            return -1
        size = buf[start + 2]
        end = start + 12 + size
        if size < 4 or end > n or buf[start] | buf[start + 1] << 8 != crc16(buf, start + 2, end):
            return -1
        return end

    def pause(us: int, flip: int) -> None:
        # No wait: the accesses themselves last about as long as the final pulse.
        mem32[0x48000400] ^= flip
        mem32[0x48000400] ^= flip

    def send_bytes(uart: "UART", frame: bytes, n: int) -> None:
        uart.write(frame)  # returns once the last byte is out
        pause(12, 0x3000)


def pack_frame(device_id: bytes, flags: int, service_index: int, command: int, payload: bytes | bytearray = b"") -> bytes:
    n = len(payload)
    pad = -n % 4
    body = (
        bytes((4 + n + pad, flags))
        + device_id
        + bytes((n, service_index, command & 0xFF, command >> 8))
        + payload
        + bytes(pad)
    )
    c = crc16(body, 0, len(body))
    return bytes((c & 0xFF, c >> 8)) + body


def iter_packets(buf: bytes | bytearray, start: int, end: int) -> "JacdacPackets":
    flags = buf[start + 3]
    device_id = bytes(buf[start + 4 : start + 12])
    p = start + 12
    while p + 4 <= end:
        n = buf[p]
        yield (
            flags,
            device_id,
            buf[p + 1],
            buf[p + 2] | buf[p + 3] << 8,
            bytes(buf[p + 4 : p + 4 + n]),
        )
        p += (4 + n + 3) & ~3


class Device:
    def __init__(self, device_id: bytes) -> None:
        self.id = device_id
        self.services = ()
        self.restarts = 0
        self.seen = 0
        self.raw = b""  # last announce payload
        self.mute = False  # a get or set got no answer since the last announce

    def index_of(self, service_class: int) -> int:
        for i, c in enumerate(self.services):
            if c == service_class:
                return i + 1
        return -1


class Bus:
    def __init__(self, uart: "UART", tx: "Pin") -> None:
        self._uart = uart
        self._tx = tx
        self._rx = bytearray()
        self._devices = {}
        self._handlers = {}  # (device id, service index) -> handler(code, payload)
        self._counters = {}  # (device id, service index) -> last event counter
        self._wanted = None  # (device id, service index, command) of the pending get
        self._reply = None
        self._ack = None  # (device id, crc) of the pending acked set
        self._acked = False
        self._holders = {}  # device id -> (module class, number) bound to it
        self._busy = False
        self._checked = ticks_ms()  # last look for devices gone
        self._kept = {}  # (device id, service index, register) -> (ticks_ms, reply)

    # -- sending
    def _write(self, frame, cut=True):
        for _ in range(3):  # let a frame being received end first
            self.poll()
            if not self._uart.any():
                break
            sleep_us(100)
        busy = self._busy
        self._busy = True  # the background callback may run inside the frame, even below
        tx = self._tx
        # Interrupts off until the line is released. KittenBot modules restart
        # under board traffic (issue #784, cause in the modules): fewer with
        # interrupts off (bench: 20 restarts in 30 s at 100 frames/s, then 7).
        # Not for the background announce (cut=False): the REPL UART has no FIFO,
        # a file sent to the board meanwhile would lose bytes and hang it.
        state = disable_irq() if cut else None
        try:
            tx.init(Pin.ALT, Pin.PULL_UP, value=0, alt=Pin.AF7_USART1)
            self._uart.sendbreak()
            pause(35, 0)  # not sleep_us(): wrong with interrupts off
            # With the final break: STM32 modules end a frame on the framing error it
            # causes. PB6 (TX) turns from the UART to a low output and back.
            send_bytes(self._uart, frame, len(frame))
            tx.init(Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        finally:
            if cut:
                enable_irq(state)
            self._busy = busy

    def send(self, device_id: bytes, service_index: int, command: int, payload: bytes | bytearray = b"", flags: int = CMD_FLAG) -> None:
        self._write(pack_frame(device_id, flags, service_index, command, payload))

    def broadcast(self, service_class: int, command: int, payload: bytes | bytearray = b"") -> None:
        device_id = bytes((service_class >> s) & 0xFF for s in (0, 8, 16, 24)) + _MARK
        self._write(pack_frame(device_id, CMD_FLAG | _CLASS_FLAG, _BROADCAST, command, payload))

    def command(self, device: "Device", service_index: int, command: int, payload: bytes | bytearray = b"") -> None:
        self.send(device.id, service_index, command, payload)

    def _wait(self, timeout_ms, done):
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < timeout_ms:
            self.poll()
            if done():
                return True
            sleep_ms(1)
        return False

    def get(self, device: "Device", service_index: int, reg: int, timeout_ms: int = 30, retries: int = 2) -> bytes | None:
        # Board frames make KittenBot modules restart, more with the rate: a
        # reading loop reuses a reply younger than _FRESH_MS.
        key = (device.id, service_index, reg)
        kept = self._kept.get(key)
        if kept is not None and ticks_diff(ticks_ms(), kept[0]) < _FRESH_MS:
            return kept[1]
        self._wanted = (device.id, service_index, _GET | reg)
        try:
            for _ in range(1 if device.mute else retries + 1):  # mute: probably unplugged
                self._reply = None
                self.send(device.id, service_index, _GET | reg)
                if self._wait(timeout_ms, lambda: self._reply is not None):
                    self._kept[key] = (ticks_ms(), self._reply)
                    return self._reply
            device.mute = True
            return None
        finally:
            self._wanted = None

    def set(self, device: "Device", service_index: int, reg: int, payload: bytes | bytearray, timeout_ms: int = 30, retries: int = 2, kind: int = _SET) -> bool:
        self._kept.pop((device.id, service_index, reg), None)  # the value changes
        frame = pack_frame(device.id, CMD_FLAG | _ACK_FLAG, service_index, kind | reg, payload)
        self._ack = (device.id, frame[0] | frame[1] << 8)
        try:
            for _ in range(1 if device.mute else retries + 1):
                self._acked = False
                self._write(frame)
                if self._wait(timeout_ms, lambda: self._acked):
                    return True
            device.mute = True
            return False
        finally:
            self._ack = None

    def subscribe(self, device_id: bytes, service_index: int, handler: "JacdacEventCallback") -> None:
        self._handlers[(device_id, service_index)] = handler

    def unsubscribe(self, device_id: bytes, service_index: int) -> None:
        self._handlers.pop((device_id, service_index), None)
        self._counters.pop((device_id, service_index), None)

    def start(self) -> None:
        self.broadcast(CONTROL, 0x0000)
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < DISCOVERY_MS:
            self.poll()
            sleep_ms(5)

    # -- receiving
    def poll(self) -> None:
        if self._busy:  # the background callback ran inside a foreground poll
            return
        self._busy = True
        try:
            self._poll()
        finally:
            self._busy = False

    def _poll(self):
        n = self._uart.any()
        if n:  # nothing new: no scan, no allocation (the usual background path)
            # read(n), not read(): on the stm32 port read() waits timeout_char at the end.
            self._rx.extend(self._uart.read(n))
            self._scan()
        now = ticks_ms()
        if ticks_diff(now, self._checked) >= _CHECK_MS:  # after reading: fresh announces
            self._checked = now
            self._forget(now)

    def _scan(self):
        buf = self._rx
        n = len(buf)
        i = 0
        pending = -1  # first place where a frame may still be arriving
        while i + 12 <= n:
            end = frame_end(buf, i, n)
            if end < 0:
                if pending < 0 and 4 <= buf[i + 2] <= _MAX_SIZE and i + 12 + buf[i + 2] > n:
                    pending = i
                i += 1
                continue
            for packet in iter_packets(buf, i, end):
                self._packet(*packet)
            i = end
            pending = -1  # a whole frame after it: that start was noise
        if pending >= 0:
            i = pending
        self._rx = buf[max(i, n - _KEEP) :]

    def _packet(self, flags, device_id, service_index, command, payload):
        if flags & CMD_FLAG:
            return  # a command: the board's own echo, or between other devices
        if service_index == CONTROL and command == 0x0000:
            if len(payload) > 4:  # no service: a brain, or the board's own echo
                self._announce(device_id, payload)
        elif service_index == _ACK_INDEX:
            if self._ack == (device_id, command):
                self._acked = True
        elif command & 0x8000:
            key = (device_id, service_index)
            handler = self._handlers.get(key)
            counter = (command >> 8) & 0x7F
            last = self._counters.get(key)
            # A repeat, or a late repeat of an older event (counter behind): dropped.
            if handler is not None and (last is None or 0 < (counter - last) & 0x7F < 64):
                self._counters[key] = counter
                handler(command & 0xFF, payload)
        elif self._wanted == (device_id, service_index, command):
            self._reply = payload

    def _announce(self, device_id, payload):
        device = self._devices.get(device_id)
        restarts = payload[0] & 0x0F  # climbs to 15 after a reset, then stays
        if device is None or restarts < device.restarts:  # new, or reset: configure again
            device = self._devices[device_id] = Device(device_id)
            for old in (self._counters, self._kept):  # events counted from 1, registers reset
                for key in [k for k in old if k[0] == device_id]:
                    del old[key]
        device.restarts = restarts
        if payload != device.raw:
            device.raw = payload
            device.services = tuple(
                payload[i] | payload[i + 1] << 8 | payload[i + 2] << 16 | payload[i + 3] << 24
                for i in range(4, len(payload) - 3, 4)
            )
        device.seen = ticks_ms()
        device.mute = False

    def _forget(self, now):
        while True:  # no list built when nothing is gone
            for device_id in self._devices:
                if ticks_diff(now, self._devices[device_id].seen) > GONE_MS:
                    break
            else:
                return
            del self._devices[device_id]  # its holder keeps it: plugged back, it is its again

    def devices(self) -> "list[Device]":
        return sorted(self._devices.values(), key=lambda d: d.id)

    # -- binding modules
    def claim(self, module: "Module") -> "Device | None":
        """The device `module` is bound to, a free one of its kind, or None."""
        key = (type(module), module._number)
        current = module._device
        if current is not None:
            device = self._devices.get(current.id)  # one lookup: _forget may run in between
            if device is not None:
                return device
        candidates = [d for d in self.devices() if module._match(d)]
        for d in candidates:
            if self._holders.get(d.id) == key:
                return d  # an object with the same number holds it
        free = [d for d in candidates if d.id not in self._holders]
        pick = None
        if current is None and not module._bound_once and module._number < len(candidates):
            first = candidates[module._number]
            if first in free:
                pick = first
        if pick is None and free:
            pick = free[0]
        if pick is not None:
            self._holders[pick.id] = key
        return pick

    def release(self, module: "Module") -> None:
        device = module._device
        if device is not None and self._holders.get(device.id) == (type(module), module._number):
            del self._holders[device.id]

    def ignored(self, module: "Module") -> int:
        """How many modules of the kind of `module` no object holds."""
        return sum(
            1 for d in self._devices.values() if module._match(d) and d.id not in self._holders
        )


_bus = None


def get_bus() -> "Bus":
    global _bus
    if _bus is None:
        from machine import UART

        uart = UART(1, 1000000, rxbuf=4096, timeout=0)
        tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)
        _bus = Bus(uart, tx)
        _bus.start()
        _start_background(_bus)
    return _bus


def _start_background(bus):
    from machine import Timer, unique_id
    from micropython import schedule

    board = unique_id()[:8]
    restarts = 0
    announced = ticks_ms() - _ANNOUNCE_MS

    def scheduled(_):
        nonlocal restarts, announced
        bus.poll()
        # Modules that hear no client announce for 2 s act as if no brain were
        # connected: slow status LED, and more restarts (issue #847). Not in a
        # frame, nor while an answer is awaited: the next tick will do.
        now = ticks_ms()
        if ticks_diff(now, announced) >= _ANNOUNCE_MS and not (bus._busy or bus._wanted or bus._ack):
            announced = now
            restarts = min(restarts + 1, 15)
            # Client, frames, broadcast and acks; then one packet sent.
            bus._write(pack_frame(board, 0, CONTROL, 0x0000, bytes((restarts, 0x0F, 1, 0))), False)

    def tick(_):
        try:
            schedule(scheduled, None)
        except RuntimeError:  # schedule queue full: the next tick polls
            pass

    bus._timer = Timer(-1, mode=Timer.PERIODIC, period=_TICK_MS, callback=tick)


class Service:
    CLASS = 0

    def __init__(self, bus: "Bus", device: "Device", index: int) -> None:
        self._bus = bus
        self._device = device
        self._index = index

    def get(self, reg: int) -> bytes | None:
        return self._bus.get(self._device, self._index, reg)

    def set(self, reg: int, payload: bytes | bytearray) -> bool:
        return self._bus.set(self._device, self._index, reg, payload)

    def command(self, command: int, payload: bytes | bytearray = b"") -> None:
        self._bus.command(self._device, self._index, command, payload)


class Module:
    _SERVICES = ()
    _EXCLUDES = ()
    _NAME = "module"
    _HUNGRY = False  # needs more current than the connector of the board gives

    def __init__(self, number: int = 0) -> None:
        self._number = number
        self._device = None
        self._configured = False
        self._services = []
        self._bound_once = False
        self._said = False

    def _match(self, device):
        for service in self._SERVICES:
            if device.index_of(service.CLASS) < 0:
                return False
        return all(c not in device.services for c in self._EXCLUDES)

    def _bind(self):
        bus = get_bus()
        bus.poll()
        device = bus.claim(self)
        if device is None:
            if self._device is not None:
                bus.release(self)
                self._device = None
                self._unbound()
            if not self._said:
                self._said = True
                _say(self._NAME, "not on the Jacdac bus", "J01")
            return False
        if device is not self._device:  # a new Device object after a reset too
            moved = self._device is not None and device.id != self._device.id
            if moved:
                bus.release(self)
            self._device = device
            self._services = [s(bus, device, device.index_of(s.CLASS)) for s in self._SERVICES]
            self._said = False
            if not self._bound_once or moved:
                self._tell_ignored(bus)
                if self._HUNGRY and not any(_POWER in d.services for d in bus.devices()):
                    _say(self._NAME, "plug in the Jacdac Power module", "J05")
            self._bound_once = True
            self._configured = False
        if not self._configured:  # until a whole configuration got its answers
            self._configured = self._configure() is not False
        return True

    def _tell_ignored(self, bus):
        ignored = bus.ignored(self)
        if ignored:
            detail = "{} on the bus, using {}...; {}({}) for another".format(
                ignored + 1,
                self._device.id.hex()[:8],
                type(self).__name__,
                1 if self._number == 0 else 0,
            )
            _say(self._NAME, detail, "J02")

    def _configure(self):
        pass

    def _unbound(self):
        pass

    def is_connected(self) -> bool:
        return self._bind()

    def device_id(self) -> str | None:
        return self._device.id.hex() if self._bind() else None

    def identify(self) -> None:
        if self._bind():
            get_bus().command(self._device, CONTROL, 0x81)


def has_nan(*values: float | tuple | list) -> bool:
    for value in values:
        if isinstance(value, (tuple, list)):
            if has_nan(*value):
                return True
        elif value - value != 0:  # nan or infinite: nan - nan and inf - inf are nan
            return True
    return False


# Loaded on first use, each from its own file: RgbRing from jacdac_rgbring.
_MODULES = (
    "devices",
    "Accelerometer",
    "EnvSensor",
    "Haptic",
    "KeycapButton",
    "LightSensor",
    "LineSensor",
    "MagnetSensor",
    "MoistureSensor",
    "PowerModule",
    "Relay",
    "RgbRing",
    "RgbStrip",
    "RotaryButton",
    "Servo",
    "Slider",
    "SolarSensor",
    "SonarSensor",
    "UltrasonicSensor",
)


def __getattr__(name: str) -> "LazyName":
    if name not in _MODULES:
        raise AttributeError(name)
    value = getattr(__import__("jacdac_" + name.lower()), name)
    globals()[name] = value
    return value
