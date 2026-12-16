# Jacdac client for the STeaMi board: the kit modules on the Jacdac connector.
# Frames, bus, and the Service and Module bases; each module class lives in
# its own file (jacdac_<module>.py), loaded on first use.
from time import sleep_ms, sleep_us, ticks_diff, ticks_ms

from machine import Pin
from micropython import const

CMD_FLAG = const(0x01)
ACK_FLAG = const(0x02)
CLASS_FLAG = const(0x04)
CONTROL = const(0)
BROADCAST = const(0x3D)
ACK_INDEX = const(0x3F)
GET = const(0x1000)
SET = const(0x2000)
NAN = float("nan")
DISCOVERY_MS = const(600)  # KittenBot modules ignore the announce request (bench)
GONE_MS = const(2000)
_MARK = b"\xaa\xaa\xaa\xaa"  # broadcast mark of the device id (jacdac-c)
_MAX_SIZE = const(240)
_KEEP = const(512)


def _say(who, detail, code):
    print("[STeaMi] {}: {} ({})".format(who, detail, code))  # noqa: T201 (coded messages)


try:
    from jacdac_native import crc16, frame_end

    NATIVE = True
except (ImportError, ValueError) as error:
    NATIVE = False
    if isinstance(error, ValueError):
        # A .mpy file built for another firmware: the plain-Python versions run.
        _say("Jacdac", "native code not loadable, update the firmware for speed", "J03")

    def crc16(buf, start, end):
        c = 0xFFFF
        for i in range(start, end):
            c ^= buf[i] << 8
            for _ in range(8):
                c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        return c

    def frame_end(buf, start, n):
        if start + 12 > n:
            return -1
        size = buf[start + 2]
        end = start + 12 + size
        if size < 4 or end > n:
            return -1
        if buf[start] | buf[start + 1] << 8 != crc16(buf, start + 2, end):
            return -1
        return end


def pack_frame(device_id, flags, service_index, command, payload=b""):
    n = len(payload)
    packet = bytearray(4 + n + (-n) % 4)
    packet[0] = n
    packet[1] = service_index
    packet[2] = command & 0xFF
    packet[3] = command >> 8
    packet[4 : 4 + n] = payload
    frame = bytearray(12 + len(packet))
    frame[2] = len(packet)
    frame[3] = flags
    frame[4:12] = device_id
    frame[12:] = packet
    c = crc16(frame, 2, len(frame))
    frame[0] = c & 0xFF
    frame[1] = c >> 8
    return bytes(frame)


def iter_packets(buf, start, end):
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
    def __init__(self, device_id):
        self.id = device_id
        self.services = ()
        self.restarts = 0
        self.seen = 0

    def index_of(self, service_class):
        for i, c in enumerate(self.services):
            if c == service_class:
                return i + 1
        return -1


class Bus:
    def __init__(self, uart, tx, tx_complete):
        self._uart = uart
        self._tx = tx
        self._tx_complete = tx_complete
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

    # -- sending
    def _write(self, frame):
        for _ in range(3):  # let a frame being received end first
            self.poll()
            if not self._uart.any():
                break
            sleep_us(100)
        tx = self._tx
        tx.init(Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)
        self._uart.sendbreak()
        sleep_us(60)
        self._uart.write(frame)
        for _ in range(1000):
            if self._tx_complete():
                break
        # Final break: STM32 modules end a frame on the framing error it causes.
        tx.init(Pin.OUT, value=0)
        sleep_us(12)
        tx.value(1)
        tx.init(Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)

    def send(self, device_id, service_index, command, payload=b"", flags=CMD_FLAG):
        self._write(pack_frame(device_id, flags, service_index, command, payload))

    def broadcast(self, service_class, command, payload=b""):
        device_id = bytes((service_class >> s) & 0xFF for s in (0, 8, 16, 24)) + _MARK
        self._write(pack_frame(device_id, CMD_FLAG | CLASS_FLAG, BROADCAST, command, payload))

    def command(self, device, service_index, command, payload=b""):
        self.send(device.id, service_index, command, payload)

    def _wait(self, timeout_ms, done):
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < timeout_ms:
            self.poll()
            if done():
                return True
            sleep_ms(1)
        return False

    def get(self, device, service_index, reg, timeout_ms=30, retries=2):
        self._wanted = (device.id, service_index, GET | reg)
        try:
            for _ in range(retries + 1):
                self._reply = None
                self.send(device.id, service_index, GET | reg)
                if self._wait(timeout_ms, lambda: self._reply is not None):
                    return self._reply
            return None
        finally:
            self._wanted = None

    def set(self, device, service_index, reg, payload, timeout_ms=30, retries=2):
        frame = pack_frame(device.id, CMD_FLAG | ACK_FLAG, service_index, SET | reg, payload)
        self._ack = (device.id, frame[0] | frame[1] << 8)
        try:
            for _ in range(retries + 1):
                self._acked = False
                self._write(frame)
                if self._wait(timeout_ms, lambda: self._acked):
                    return True
            return False
        finally:
            self._ack = None

    def subscribe(self, device_id, service_index, handler):
        self._handlers[(device_id, service_index)] = handler

    def unsubscribe(self, device_id, service_index):
        self._handlers.pop((device_id, service_index), None)
        self._counters.pop((device_id, service_index), None)

    def start(self):
        self.broadcast(CONTROL, 0x0000)
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < DISCOVERY_MS:
            self.poll()
            sleep_ms(5)

    # -- receiving
    def poll(self):
        if self._busy:  # the background callback ran inside a foreground poll
            return
        self._busy = True
        try:
            self._poll()
        finally:
            self._busy = False

    def _poll(self):
        data = self._uart.read()
        if data:
            self._rx.extend(data)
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
        self._forget()

    def _packet(self, flags, device_id, service_index, command, payload):
        if flags & CMD_FLAG:
            return  # a command: the board's own echo, or between other devices
        if service_index == CONTROL and command == 0x0000 and len(payload) >= 4:
            self._announce(device_id, payload)
        elif service_index == ACK_INDEX:
            if self._ack == (device_id, command):
                self._acked = True
        elif command & 0x8000:
            key = (device_id, service_index)
            handler = self._handlers.get(key)
            counter = (command >> 8) & 0x7F
            if handler is not None and self._counters.get(key) != counter:
                self._counters[key] = counter
                handler(command & 0xFF, payload)
        elif self._wanted == (device_id, service_index, command):
            self._reply = payload

    def _announce(self, device_id, payload):
        device = self._devices.get(device_id)
        if device is None:
            device = self._devices[device_id] = Device(device_id)
        device.restarts = payload[0] & 0x0F
        device.services = tuple(
            payload[i] | payload[i + 1] << 8 | payload[i + 2] << 16 | payload[i + 3] << 24
            for i in range(4, len(payload) - 3, 4)
        )
        device.seen = ticks_ms()

    def _forget(self):
        now = ticks_ms()
        for device_id in [
            k for k, d in self._devices.items() if ticks_diff(now, d.seen) > GONE_MS
        ]:
            del self._devices[device_id]
            self._holders.pop(device_id, None)

    def devices(self):
        return sorted(self._devices.values(), key=lambda d: d.id)

    # -- binding modules
    def claim(self, module):
        """The device `module` is bound to, a free one of its kind, or None."""
        key = (type(module), module._number)
        current = module._device
        if current is not None and current.id in self._devices:
            return self._devices[current.id]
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

    def release(self, module):
        device = module._device
        if device is not None and self._holders.get(device.id) == (type(module), module._number):
            del self._holders[device.id]

    def ignored(self, module):
        """How many modules of the kind of `module` no object holds."""
        return sum(
            1 for d in self._devices.values() if module._match(d) and d.id not in self._holders
        )


_bus = None


def get_bus():
    global _bus
    if _bus is None:
        from machine import UART, mem32

        uart = UART(1, 1000000, rxbuf=4096, timeout=0)
        tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)
        _bus = Bus(uart, tx, lambda: mem32[0x4001381C] & 0x40)  # USART1_ISR.TC
        _bus.start()
        _start_background(_bus)
    return _bus


def _start_background(bus):
    from machine import Timer
    from micropython import schedule

    def scheduled(_):
        bus.poll()

    def tick(_):
        try:
            schedule(scheduled, None)
        except RuntimeError:  # schedule queue full: the next tick polls
            pass

    bus._timer = Timer(-1, mode=Timer.PERIODIC, period=20, callback=tick)


class Service:
    CLASS = 0

    def __init__(self, bus, device, index):
        self._bus = bus
        self._device = device
        self._index = index

    def get(self, reg):
        return self._bus.get(self._device, self._index, reg)

    def set(self, reg, payload):
        return self._bus.set(self._device, self._index, reg, payload)

    def command(self, command, payload=b""):
        self._bus.command(self._device, self._index, command, payload)


class Module:
    _SERVICES = ()
    _EXCLUDES = ()
    _NAME = "module"

    def __init__(self, number=0):
        self._number = number
        self._device = None
        self._restarts = 0
        self._services = []
        self._bound_once = False
        self._missing_said = False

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
            if not self._missing_said:
                self._missing_said = True
                _say(self._NAME, "not on the Jacdac bus", "J01")
            return False
        if device is not self._device or device.restarts < self._restarts:
            moved = self._device is not None and device.id != self._device.id
            if moved:
                bus.release(self)
            self._device = device
            self._services = [s(bus, device, device.index_of(s.CLASS)) for s in self._SERVICES]
            self._missing_said = False
            if not self._bound_once or moved:
                self._tell_ignored(bus)
            self._bound_once = True
            self._configure()
        self._restarts = device.restarts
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

    def is_connected(self):
        return self._bind()

    def device_id(self):
        return self._device.id.hex() if self._bind() else None

    def identify(self):
        if self._bind():
            get_bus().command(self._device, CONTROL, 0x81)


def has_nan(*values):
    for value in values:
        if isinstance(value, (tuple, list)):
            if has_nan(*value):
                return True
        elif value != value:  # noqa: PLR0124 (nan is the only value unequal to itself)
            return True
    return False


_NAMES = {
    926152985: "Keycap Button",
    984959466: "Rotary Button",
    1054684252: "Slider",
    973683863: "Light Sensor",
    1017391393: "Light Sensor",
    881631743: "Magnet Sensor",
    1018441315: "Magnet Sensor",
    924243657: "RGB Ring",
    946180442: "RGB Ring",
    1031216668: "Accelerometer",
    998683858: "Env Sensor",
    837852806: "Haptic",
    1015787249: "Power",
    830413461: "Relay",
    1033734884: "RGB Strip",
    918447378: "Servo",
    983895657: "Ultrasonic Sensor",
}
_products = {}  # device id -> product identifier, read once


def devices():
    bus = get_bus()
    bus.poll()
    listing = []
    for device in bus.devices():
        product = _products.get(device.id)
        if product is None:
            reply = bus.get(device, CONTROL, 0x181)
            if reply and len(reply) >= 4:
                product = reply[0] | reply[1] << 8 | reply[2] << 16 | reply[3] << 24
                _products[device.id] = product
        name = _NAMES.get(product)
        if name is None:
            classes = " ".join("{:08x}".format(c) for c in device.services)
            name = "{} {}".format(product if product is not None else "?", classes)
        print(device.id.hex(), name)  # noqa: T201 (the listing asked for)
        listing.append((device.id.hex(), name))
    return listing


_MODULES = {"LightSensor": "jacdac_lightsensor", "RgbRing": "jacdac_rgbring"}


def __getattr__(name):
    module = _MODULES.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(__import__(module), name)
    globals()[name] = value
    return value
