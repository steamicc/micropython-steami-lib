"""A simulated Jacdac line, and the loading of the jacdac library on CPython.

load_jacdac() puts lib/jacdac on sys.path, installs a fake `machine` and the
`micropython` stub, gives `time` the MicroPython tick functions, and imports
`jacdac` fresh. With native=False, importing `jacdac_native` raises the
ValueError MicroPython raises for a .mpy file built for another firmware.
With a FakeClock, the library's ticks and sleeps run on that clock.

FakeLine stands for the Jacdac cable: the board's UART and TX pin, and the
modules plugged on it (FakeJacdacDevice). Like the real line, it sends back
to the board every frame the board writes, each frame preceded by the 0x00
byte a break produces. Modules announce every 500 ms of clock time and
answer the frames addressed to them.
"""

import importlib
import importlib.abc
import importlib.util
import struct
import sys
import time
import types
from pathlib import Path

from tests.fake_machine import micropython_stub

LIB = Path(__file__).parent.parent.parent / "lib" / "jacdac"
MODULES = (
    "jacdac",
    "jacdac_native",
    "jacdac_devices",
    "jacdac_lightsensor",
    "jacdac_rgbring",
    "jacdac_keycapbutton",
    "jacdac_rotarybutton",
    "jacdac_slider",
    "jacdac_choose",
    "jacdac_magnetsensor",
)


class _IncompatibleNative(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    """Makes `import jacdac_native` fail as an incompatible .mpy file does."""

    def find_spec(self, name, path=None, target=None):
        if name == "jacdac_native":
            return importlib.util.spec_from_loader(name, self)
        return None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        raise ValueError("incompatible .mpy file")


def _tick_functions():
    monotonic = getattr(time, "monotonic", time.perf_counter)
    defaults = {
        "ticks_ms": lambda: int(monotonic() * 1000),
        "ticks_us": lambda: int(monotonic() * 1000000),
        "ticks_diff": lambda a, b: a - b,
        "sleep_ms": lambda ms: time.sleep(ms / 1000),
        "sleep_us": lambda us: time.sleep(us / 1000000),
    }
    for name, function in defaults.items():
        if not hasattr(time, name):
            setattr(time, name, function)


def cleanup_jacdac():
    """Forget the jacdac modules and the fakes, and the incompatible-native finder."""
    for name in MODULES:
        sys.modules.pop(name, None)
    sys.modules.pop("machine", None)
    sys.modules.pop("micropython", None)
    sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, _IncompatibleNative)]
    if str(LIB) in sys.path:
        sys.path.remove(str(LIB))


_IRQ_STATE = 0x5A  # what the fake disable_irq returns, for enable_irq to get back
_lines = []  # the FakeLine of the test, where disable_irq and enable_irq are logged


def _disable_irq():
    if _lines:
        _lines[-1].log.append(("disable_irq",))
    return _IRQ_STATE


def _enable_irq(state):
    if _lines:
        _lines[-1].log.append(("enable_irq", state))


def load_jacdac(native=True, clock=None):
    """Import a fresh `jacdac` on CPython and return it."""
    cleanup_jacdac()
    fake_machine = types.ModuleType("machine")
    fake_machine.Pin = FakeTxPin
    fake_machine.UART = FakeUart
    fake_machine.disable_irq = _disable_irq
    fake_machine.enable_irq = _enable_irq
    sys.modules["machine"] = fake_machine
    sys.modules["micropython"] = micropython_stub
    _tick_functions()
    sys.path.insert(0, str(LIB))
    if not native:
        sys.meta_path.insert(0, _IncompatibleNative())
    module = importlib.import_module("jacdac")
    if clock is not None:
        for name in ("ticks_ms", "ticks_us", "ticks_diff", "sleep_ms", "sleep_us"):
            if hasattr(module, name):
                setattr(module, name, getattr(clock, name))
    return module


def crc16(data):
    c = 0xFFFF
    for byte in data:
        c ^= byte << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame(device_id, flags, service_index, command, payload=b""):
    """A Jacdac frame with one packet, built independently of the library."""
    n = len(payload)
    packet = bytes([n, service_index]) + struct.pack("<H", command) + payload + bytes(-n % 4)
    body = bytes([len(packet), flags]) + device_id + packet
    return struct.pack("<H", crc16(body)) + body


class FakeClock:
    """Microsecond clock; time only moves on sleeps and advance()."""

    def __init__(self):
        self.us = 1_000_000
        self.line = None

    def ticks_ms(self):
        return self.us // 1000

    def ticks_us(self):
        return self.us

    @staticmethod
    def ticks_diff(a, b):
        return a - b

    def sleep_us(self, us):
        if self.line is not None:
            self.line.log.append(("sleep_us", us))
        self.advance(us)

    def sleep_ms(self, ms):
        self.advance(ms * 1000)

    def advance(self, us):
        while us > 0:
            step = min(us, 1000)
            self.us += step
            us -= step
            if self.line is not None:
                self.line.tick()


class FakeUart:
    """The board's UART on the line: what the line sends waits in `rx`."""

    def __init__(self, line=None, *args, **kwargs):
        self.line = line
        self.rx = bytearray()

    def read(self, n=None):
        if n is None:  # on the stm32 port, read() waits timeout_char after the last byte
            self.line.log.append(("read waits",))
            n = len(self.rx)
        if not self.rx:
            return None
        data = bytes(self.rx[:n])
        del self.rx[:n]
        return data

    def any(self):
        return len(self.rx)

    def write(self, data):
        data = bytes(data)
        self.line.log.append(("write", data))
        self.line.transmit(data)
        return len(data)

    def sendbreak(self):
        self.line.log.append(("sendbreak",))


class FakeTxPin:
    """The TX pin: records every mode change and level in the line's log."""

    IN = 0
    OUT = 1
    ALT = 2
    ALT_OPEN_DRAIN = 3
    PULL_UP = 1
    AF7_USART1 = 7

    def __init__(self, line=None, *args, **kwargs):
        self.line = line

    def init(self, mode=-1, pull=-1, *, value=None, alt=-1):
        self.line.log.append(("init", mode, pull, value, alt))

    def value(self, level=None):
        self.line.log.append(("value", level))


class FakeJacdacDevice:
    """A module on the line: announces, answers gets, records sets and commands.

    `registers` maps (service index, register) to the bytes a get returns; a
    plain register number means service index 1.
    """

    def __init__(
        self,
        id_hex,
        services,
        registers=None,
        restarts=1,
        answers_services=False,
        acks=True,
        product=None,
    ):
        self.id = bytes.fromhex(id_hex)
        self.services = tuple(services)
        self.registers = {}
        for key, value in (registers or {}).items():
            self.registers[key if isinstance(key, tuple) else (1, key)] = value
        if product is not None:
            self.registers[(0, 0x181)] = struct.pack("<I", product)
        self.restarts = restarts
        self.answers_services = answers_services
        self.acks = acks
        self.silent = False
        self.ack_after = 0
        self.writes = []
        self.commands = []
        self.counter = 0
        self.last_announce = None
        self.attempts = 0

    def announce(self):
        payload = struct.pack("<HBB", self.restarts & 0x0F, 0, 0)
        payload += b"".join(struct.pack("<I", c) for c in self.services)
        return frame(self.id, 0x00, 0, 0x0000, payload)

    def handle(self, data):
        """Frames this module sends back for a frame it receives."""
        flags, device_id = data[3], data[4:12]
        packets = []
        p = 12
        while p + 4 <= 12 + data[2]:
            n = data[p]
            command = data[p + 2] | data[p + 3] << 8
            packets.append((data[p + 1], command, bytes(data[p + 4 : p + 4 + n])))
            p += (4 + n + 3) & ~3
        out = []
        if flags & 0x04:
            if device_id[4:] != b"\xaa" * 4:  # no broadcast mark: real modules drop it
                return out
            service_class = struct.unpack("<I", device_id[:4])[0]
            for _, command, _ in packets:
                if service_class == 0 and command == 0 and self.answers_services:
                    out.append(self.announce())
            return out
        if device_id != self.id or not flags & 0x01 or self.silent:
            return out
        for index, command, payload in packets:
            kind, reg = command & 0xF000, command & 0x0FFF
            if kind == 0x1000 and (index, reg) in self.registers:
                out.append(frame(self.id, 0x00, index, command, self.registers[(index, reg)]))
            elif kind == 0x2000:
                self.attempts += 1
                if self.attempts > self.ack_after:
                    self.writes.append((index, reg, payload))
                    self.registers[(index, reg)] = payload
                    if flags & 0x02 and self.acks:
                        crc = data[0] | data[1] << 8
                        out.append(frame(self.id, 0x00, 0x3F, crc))
            else:
                self.commands.append((index, command, payload))
        return out

    def event(self, index, code, payload=b""):
        self.counter = (self.counter + 1) & 0x7F
        command = 0x8000 | self.counter << 8 | code
        return frame(self.id, 0x00, index, command, payload)


class FakeLine:
    """The Jacdac cable, its modules, and the board's UART and TX pin on it."""

    def __init__(self, clock):
        self.clock = clock
        clock.line = self
        self.log = []
        self.devices = []
        self.uart = FakeUart(self)
        self.tx = FakeTxPin(self)
        self.complete_after = 0
        _lines[:] = [self]

    def tx_complete(self):
        self.log.append(("tc",))
        if self.complete_after > 0:
            self.complete_after -= 1
            return False
        return True

    def plug(self, device, announce=True):
        self.devices.append(device)
        device.last_announce = None
        if announce:
            self.inject(device.announce())
            device.last_announce = self.clock.ticks_ms()

    def unplug(self, device):
        self.devices.remove(device)

    def inject(self, data, break_byte=True):
        if break_byte:
            self.uart.rx.extend(b"\x00")
        self.uart.rx.extend(data)

    def announce_all(self):
        for device in self.devices:
            self.inject(device.announce())
            device.last_announce = self.clock.ticks_ms()

    def emit(self, device, index, code, payload=b"", repeats=3):
        data = device.event(index, code, payload)
        for _ in range(repeats):
            self.inject(data)

    def transmit(self, data):
        self.inject(data)
        for device in list(self.devices):
            for answer in device.handle(data):
                self.inject(answer)

    def tick(self):
        now = self.clock.ticks_ms()
        for device in self.devices:
            if device.last_announce is None or now - device.last_announce >= 500:
                self.inject(device.announce())
                device.last_announce = now
