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

    def devices(self):
        return sorted(self._devices.values(), key=lambda d: d.id)
