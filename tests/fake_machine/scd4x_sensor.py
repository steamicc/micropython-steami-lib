"""Fake Sensirion SCD4x, which checks the protocol of its datasheet (version 1.7).

The sensor takes commands of 16 bits, so the registers of FakeI2C do not fit.
Time is simulated: attach() gives the driver a clock that only sleep_ms()
moves, and the tests do not wait. Like the board, sleep_ms(n) may end up to
1 ms early.

A command sent during the execution time of the previous one, or forbidden
while the sensor measures, raises AssertionError: it is a fault of the
driver, never hidden by its handling of OSError.
"""

import errno
import sys

ADDRESS = 0x62

IDLE = "idle"
ASLEEP = "asleep"
PERIODIC = "periodic"

# Command: execution time in ms (table 9).
_SEND = {
    0x21B1: 0, 0x21AC: 0, 0x3F86: 500, 0x3615: 800, 0x3632: 1200, 0x3646: 30,
    0x219D: 5000, 0x36E0: 1, 0x36F6: 30,
}  # fmt: skip
# Read command: the setting it returns.
_READ = {
    0x2318: "offset", 0x2322: "altitude", 0xE000: "pressure", 0x2313: "asc",
    0x233F: "target", 0x2340: "initial", 0x234B: "standard",
}  # fmt: skip
# Write command: the setting it changes.
_WRITE = {
    0x241D: "offset", 0x2427: "altitude", 0xE000: "pressure", 0x2416: "asc",
    0x243A: "target", 0x2445: "initial", 0x244E: "standard",
}  # fmt: skip
_WHILE_MEASURING = {0xEC05, 0xE4B8, 0x3F86, 0xE000}
_SINGLE_SHOT_ONLY = {0x219D, 0x36E0, 0x36F6, 0x2445, 0x2340, 0x244E, 0x234B}
_VARIANT_WORDS = {0: 0x0440, 1: 0x1440, 5: 0x5441}  # examples of table 31


def crc8(data):
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x31) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class Clock:
    """The time functions of MicroPython, on a time that only sleeps move."""

    def __init__(self):
        self.now = 1000

    def ticks_ms(self):
        return self.now

    def sleep_ms(self, ms):
        self.now += max(ms - 1, 0)
        if ms <= 1:
            self.now += ms  # polling must always end


class FakeSCD4x:
    """An SCD4x alone on its I2C bus. variant: 0 (SCD40), 1 (SCD41) or 5 (SCD43)."""

    def __init__(self, clock, variant=1, state=IDLE, present=True, address=ADDRESS):
        self.clock = clock
        self.variant = variant
        self.state = state
        self.present = present
        self.address = address
        self.words = [500, 0x6667, 0x5EB9]  # 500 ppm, 25 °C, 37 %RH (table 11)
        self.settings = {
            "offset": 0x0912, "altitude": 0, "pressure": 1013, "asc": 1,
            "target": 400, "initial": 44, "standard": 156,
        }  # fmt: skip
        self.calibration_answer = 0x7FCE
        self.self_test_answer = 0
        self.bad_words = ()  # words of the next answers sent with a wrong checksum
        self.refuse_read = False  # True: no answer to a read
        self.stuck = False  # True: never a new measurement
        self.log = []  # (command, word or None)
        self._period_ms = 5000
        self._start = 0
        self._read_count = 0
        self._single_shot = False
        self._busy_until = 0
        self._answer = None

    # --- bus ---

    def writeto(self, addr, buf, stop=True):
        self._check(addr)
        assert self.clock.now >= self._busy_until, "command during the previous one"
        command = (buf[0] << 8) | buf[1]
        value = None
        if len(buf) > 2:
            assert len(buf) == 5 and crc8(buf[2:4]) == buf[4], "bad word"
            value = (buf[2] << 8) | buf[3]
        self.log.append((command, value))
        if command in _SINGLE_SHOT_ONLY and self.variant == 0:
            raise OSError(errno.ENODEV)
        if self.state == ASLEEP:
            if command == 0x36F6:
                self.state = IDLE
                self._busy_until = self.clock.now + 30
            raise OSError(errno.ENODEV)  # wake_up is not acknowledged either
        assert self.state != PERIODIC or command in _WHILE_MEASURING, hex(command)
        self._run(command, value)

    def readfrom(self, addr, nbytes, stop=True):
        self._check(addr)
        assert self.clock.now >= self._busy_until, "read before the end of the command"
        if self._answer is None or self.refuse_read:
            raise OSError(errno.ENODEV)
        data = b""
        for i, word in enumerate(self._answer):
            raw = bytes((word >> 8, word & 0xFF))
            data += raw + bytes((crc8(raw) ^ (i in self.bad_words),))
        self._answer = None
        assert len(data) == nbytes
        return data

    def _check(self, addr):
        if not self.present or addr != self.address:
            raise OSError(errno.ENODEV)

    def cut_power(self):
        """Lose the supply for an instant: back to idle, without any measurement."""
        self.state = IDLE
        self._single_shot = False
        self._read_count = 0
        self._busy_until = 0
        self._answer = None

    # --- sensor ---

    def _count(self):
        """Number of measurements made since the start of the current mode."""
        if self.stuck:
            return 0
        if self.state == PERIODIC:
            return (self.clock.now - self._start) // self._period_ms
        return 1 if self._single_shot else 0

    def _run(self, command, value):  # noqa: C901
        delay = _SEND.get(command, 1)
        self._answer = None
        if value is not None and command in _WRITE:
            self.settings[_WRITE[command]] = value
        elif command == 0x362F:
            delay = 400
            self._answer = [self.calibration_answer]
        elif command in _READ:
            self._answer = [self.settings[_READ[command]]]
        elif command == 0x3682:
            self._answer = [0xF896, 0x9F07, 0x3BBE]  # table 27
        elif command == 0x202F:
            self._answer = [_VARIANT_WORDS[self.variant]]
        elif command == 0x3639:
            delay = 10000
            self._answer = [self.self_test_answer]
        elif command == 0xE4B8:
            self._answer = [0x8006 if self._count() > self._read_count else 0x8000]
        elif command == 0xEC05:
            if self._count() > self._read_count:
                self._answer = list(self.words)
                self._read_count = self._count()
        elif command in (0x21B1, 0x21AC):
            self.state = PERIODIC
            self._period_ms = 5000 if command == 0x21B1 else 30000
            self._start = self.clock.now
            self._read_count = 0
        elif command == 0x3F86:
            self.state = IDLE
            self._single_shot = False
        elif command == 0x219D:
            self._single_shot = True
            self._read_count = 0
        elif command == 0x36E0:
            self.state = ASLEEP
        else:
            assert command in _SEND, "unknown command " + hex(command)
        self._busy_until = self.clock.now + delay


def attach(clock=None, module="scd4x.device"):
    """Give the simulated clock to the loaded driver module, and return it."""
    clock = clock or Clock()
    device = sys.modules[module]
    device.sleep_ms = clock.sleep_ms
    device.ticks_ms = clock.ticks_ms
    return clock
