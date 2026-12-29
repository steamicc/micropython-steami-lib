"""A simulated Jacdac line, and the loading of the jacdac library on CPython.

load_jacdac() puts lib/jacdac on sys.path, installs a fake `machine` and the
`micropython` stub, gives `time` the MicroPython tick functions, and imports
`jacdac` fresh. With native=False, importing `jacdac_native` raises the
ValueError MicroPython raises for a .mpy file built for another firmware.
With a FakeClock, the ticks, sleeps and frame pauses run on that
clock; without one, the frame pauses do nothing (the PC has no SysTick).
The native start(), a whole frame after a look, looks at what the FakeLine has
coming (FakeLine.later): it refuses as soon as the line is low, else sends the
frame once the time asked has passed on the clock.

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
EMULATOR = Path(__file__).parent.parent / "jacdac_emulator"
if str(EMULATOR) not in sys.path:
    sys.path.append(str(EMULATOR))

from jacdac_model import ModuleModel  # noqa: E402

MODULES = (
    "jacdac",
    "jacdac_byteport",
    "jacdac_port_stm32wb",
    "jacdac_native",
    "jacdac_devices",
    "jacdac_lightsensor",
    "jacdac_rgbring",
    "jacdac_keycapbutton",
    "jacdac_rotarybutton",
    "jacdac_slider",
    "jacdac_choose",
    "jacdac_magnetsensor",
    "jacdac_sensor",
    "jacdac_envsensor",
    "jacdac_ultrasonicsensor",
    "jacdac_accelerometer",
    "jacdac_moisturesensor",
    "jacdac_phsensor",
    "jacdac_solarsensor",
    "jacdac_sonarsensor",
    "jacdac_linesensor",
    "jacdac_relay",
    "jacdac_haptic",
    "jacdac_servo",
    "jacdac_rgbstrip",
    "jacdac_powermodule",
    "jacdac_emulator",  # imports jacdac: a stale copy would hold an old one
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


class FakeMem32(dict):
    """machine.mem32: 0 where nothing was written; the stores are logged on the line."""

    def __missing__(self, address):
        return 0

    def __setitem__(self, address, value):
        if _lines:
            _lines[-1].log.append(("mem32", address, value))
        super().__setitem__(address, value)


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
    fake_machine.Timer = None  # for the tests that need one to set
    fake_machine.mem32 = FakeMem32()
    fake_machine.unique_id = lambda: bytes(range(0x31, 0x3D))
    fake_machine.disable_irq = _disable_irq
    fake_machine.enable_irq = _enable_irq
    sys.modules["machine"] = fake_machine
    sys.modules["micropython"] = micropython_stub
    _tick_functions()
    sys.path.insert(0, str(LIB))
    if not native:
        sys.meta_path.insert(0, _IncompatibleNative())
    module = importlib.import_module("jacdac")
    port = importlib.import_module("jacdac_port_stm32wb")
    if native:  # the native pause reads real registers
        port.pause = lambda us, flip: None

        def send_bytes(uart, data, n):  # like the native one, on the fake UART
            uart.write(data[:n])
            port.pause(12, 0x3000)

        port.send_bytes = send_bytes

        def irqs(saved, low, high):  # the native one stores in the NVIC
            if _lines:
                _lines[-1].log.append(("irqs_off", low, high) if low or high else ("irqs_on",))

        port.irqs = irqs

        def start(us, uart, data, n):  # the native one reads PB7 and SysTick
            line = _lines[-1] if _lines else None
            if line is not None:
                line.log.append(("start", us))
                if clock is not None:
                    low = line.next_low(clock.us + us)
                    if low is not None:
                        clock.advance(low - clock.us)
                        line.arrive(clock.us)
                        return False
                    line.arrive(clock.us + us)  # bytes the line was not seen low for
                    clock.advance(us)
                line.log.append(("sendbreak",))  # with PB6 turned push-pull
            else:  # another fake UART (the emulator's): it has its own break
                uart.sendbreak()
            port.pause(53, 0)
            port.send_bytes(uart, data, n)
            if line is not None:  # OTYPER, shown as the init() of the other path
                line.tx.init(FakeTxPin.ALT_OPEN_DRAIN, FakeTxPin.PULL_UP, alt=FakeTxPin.AF7_USART1)
            return True

        port.start = start
    if clock is not None:
        port.pause = clock.pause
        for name in ("ticks_ms", "ticks_us", "ticks_diff", "sleep_ms", "sleep_us"):
            if hasattr(module, name):
                setattr(module, name, getattr(clock, name))
    return module


def stm32_port(uart, tx):
    """The STeaMi's port of the loaded library, already started on this UART and TX pin."""
    port = sys.modules["jacdac_port_stm32wb"].Port()
    port._uart = uart
    port._tx = tx
    return port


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

    def pause(self, us, flip):
        if self.line is not None:
            self.line.log.append(("pause", us, flip))
        self.advance(us)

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


class FakeJacdacDevice(ModuleModel):
    """A module on the line: the shared model, with frames built by frame().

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
        super().__init__(
            bytes.fromhex(id_hex), services, registers, restarts, answers_services, acks, product
        )

    def announce(self):
        """One more announce: its counter climbs each time, as in the modules (jacdac-c)."""
        data = frame(self.id, 0x00, 0, 0x0000, self.announce_payload())
        self.climb()
        return data

    def handle(self, data):
        """Frames this module sends back for a frame it receives."""
        flags, device_id = data[3], data[4:12]
        crc = data[0] | data[1] << 8
        out = []
        p = 12
        while p + 4 <= 12 + data[2]:
            n = data[p]
            command = data[p + 2] | data[p + 3] << 8
            payload = bytes(data[p + 4 : p + 4 + n])
            for index, answer, body in super().handle(
                flags, device_id, data[p + 1], command, payload, crc
            ):
                out.append(frame(self.id, 0x00, index, answer, body))
            p += (4 + n + 3) & ~3
        return out

    def event(self, index, code, payload=b""):
        index, command, payload = super().event(index, code, payload)
        return frame(self.id, 0x00, index, command, payload)


class SleepingSensor(FakeJacdacDevice):
    """A sensor of the kit B: it sleeps after a power-up, as the real ones do.

    Asleep, it answers `stale` (None: nothing) and tells no event. Its intensity
    register (0x001) wakes it; it measures `wake_ms` later. Times seen on the kit:
    70 ms for the Accelerometer, 175 ms for the Env Sensor. With `ready_once_asked`
    it still tells "initializing" until a reading is asked, as the real Env Sensor.
    """

    def __init__(
        self,
        clock,
        id_hex,
        services,
        registers,
        stale=None,
        wake_ms=175,
        ready_once_asked=False,
    ):
        super().__init__(id_hex, services, registers)
        self._clock = clock
        self._stale = stale
        self._wake_ms = wake_ms
        self._woken = {}  # service index -> ticks_ms of the wake-up
        self._ready_once_asked = ready_once_asked
        self._asked = set()  # the services whose reading was asked while awake

    def awake(self, index=1):
        since = self._woken.get(index)
        return since is not None and self._clock.ticks_ms() - since >= self._wake_ms

    def handle(self, data):
        index, reg = data[13], data[14] | data[15] << 8
        if data[4:12] == self.id and not self.silent:
            if reg == 0x2001:
                if data[16]:
                    self._woken.setdefault(index, self._clock.ticks_ms())
                else:
                    self._woken.pop(index, None)
            elif reg == 0x1103:
                asked = index in self._asked or not self._ready_once_asked
                status = 0 if self.awake(index) and asked else 1 if index in self._woken else 3
                return [frame(self.id, 0x00, index, reg, bytes((status, 0, 0, 0)))]
            elif reg == 0x1101 and not self.awake(index):
                if self._stale is None:
                    return []
                return [frame(self.id, 0x00, index, reg, self._stale)]
            elif reg == 0x1101:
                self._asked.add(index)
        return super().handle(data)


class FakeLine:
    """The Jacdac cable, its modules, and the board's UART and TX pin on it.

    A jacdac_port.Port made on the line takes the place of the UART: it sets
    `port`, and gets whole frames.
    """

    def __init__(self, clock, echo=True):
        self.clock = clock
        self.echo = echo  # False: as on the STeaMi, whose interrupts are off as it sends
        clock.line = self
        self.log = []
        self.devices = []
        self.port = None
        self.coming = []  # (clock time in us, bytes, whether the line is seen low)
        self.uart = FakeUart(self)
        self.tx = FakeTxPin(self)
        _lines[:] = [self]

    def stm32_port(self):
        return stm32_port(self.uart, self.tx)

    def plug(self, device, announce=True):
        self.devices.append(device)
        device.last_announce = None
        if announce:
            self.inject(device.announce())
            device.last_announce = self.clock.ticks_ms()

    def unplug(self, device):
        self.devices.remove(device)

    def inject(self, data, break_byte=True):
        if self.port is not None:
            self.port.deliver(data)
            return
        if break_byte:
            self.uart.rx.extend(b"\x00")
        self.uart.rx.extend(data)

    def later(self, us, data=b"", low=True):
        """What a module puts on the line `us` from now: bytes as they are (no break
        byte added), or a low level alone. With low=False the bytes come without the
        line being seen low, as when an interrupt hides them from the look."""
        self.coming.append((self.clock.us + us, bytes(data), low))

    def next_low(self, until):
        """The first time up to `until` the line is low, None if it stays high."""
        return min((at for at, _, low in self.coming if low and at <= until), default=None)

    def arrive(self, until):
        """Receives what was due up to `until`."""
        due = [entry for entry in self.coming if entry[0] <= until]
        self.coming = [entry for entry in self.coming if entry[0] > until]
        for _, data, _ in sorted(due):
            self.uart.rx.extend(data)

    def announce_all(self):
        for device in self.devices:
            self.inject(device.announce())
            device.last_announce = self.clock.ticks_ms()

    def emit(self, device, index, code, payload=b"", repeats=3):
        data = device.event(index, code, payload)
        for _ in range(repeats):
            self.inject(data)

    def transmit(self, data, echo=True):
        if echo and self.echo:  # the UART hears what it sends
            self.inject(data)
        for device in list(self.devices):
            for answer in device.handle(data):
                self.inject(answer)

    def tick(self):
        self.arrive(self.clock.us)
        now = self.clock.ticks_ms()
        for device in self.devices:
            if device.last_announce is None or now - device.last_announce >= 500:
                self.inject(device.announce())
                device.last_announce = now
        if self.port is not None:
            self.port.tick()


class _WireSide:
    """What FakeUart and FakeTxPin need of their line, for one end of a FakeWire."""

    def __init__(self, wire, uart_name):
        self.wire = wire
        self.uart_name = uart_name
        self.log = wire.log

    def transmit(self, data):
        self.wire.transmit(data)


class FakeWire:
    """A Jacdac cable with two boards, A and B, each with a UART and TX pin.

    A frame written on either UART reaches both `rx`, preceded by the 0x00 byte
    a break produces. The `on_tick` callables run at each clock tick; one that
    is already running is not entered again (a sleep inside it ticks the clock).
    """

    def __init__(self, clock):
        self.clock = clock
        clock.line = self
        self.log = []
        self.on_tick = []
        self._running = False
        side_a = _WireSide(self, "a")
        side_b = _WireSide(self, "b")
        self.uart_a = FakeUart(side_a)
        self.tx_a = FakeTxPin(side_a)
        self.uart_b = FakeUart(side_b)
        self.tx_b = FakeTxPin(side_b)

    def inject(self, data, break_byte=True):
        for uart in (self.uart_a, self.uart_b):
            if break_byte:
                uart.rx.extend(b"\x00")
            uart.rx.extend(data)

    def transmit(self, data):
        self.inject(data)

    def tick(self):
        if self._running:
            return
        self._running = True
        try:
            for callback in list(self.on_tick):
                callback()
        finally:
            self._running = False
