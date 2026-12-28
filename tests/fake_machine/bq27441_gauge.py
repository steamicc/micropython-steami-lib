"""Control() subcommands of a fake BQ27441 fuel gauge.

On the gauge, the CFGUPMODE bit of Flags() (0x06) follows the Control() (0x00)
subcommands: SET_CFGUPDATE raises it once the gauge is unsealed, SOFT_RESET,
EXIT_CFGUPDATE and EXIT_RESIM clear it on the way out. A soft reset also seals
the gauge. A fixed FLAGS value cannot test both enter_config() and
exit_config().
"""

CONTROL = 0x00
FLAGS = 0x06
CFGUPMODE = 0x10
DESIGN_CAPACITY = 0x3C
DATA_CLASS = 0x3E
BLOCK_DATA = 0x40

_STATUS = 0x0000
_DEVICE_TYPE = 0x0001
_SET_CFGUPDATE = 0x0013
_SEALED = 0x0020
_SOFT_RESET = 0x0042
_LEAVE_CFGUPDATE = (0x0042, 0x0043, 0x0044)  # SOFT_RESET, EXIT_CFGUPDATE, EXIT_RESIM
_UNSEAL_KEY = 0x8000

_DEVICE_ID = 0x0421
_STATUS_SS = 1 << 13
_STATUS_INITCOMP = 1 << 7
_CLASS_STATE = 82
_CAPACITY_OFFSET = 10

# Measured on a V1c: the gauge starts again in 1 s to 3 s after a soft reset, and
# refuses the unseal keys for 4 s after it was sealed or after a refused key.
START_MS = 3100
KEYS_MS = 4000


class Gauge:
    """Follow the writes to the registers (register -> bytes) of a gauge.

    Give `now`, a function that returns milliseconds, to follow the delays of
    the real gauge too: without it, the gauge is always ready.
    """

    def __init__(self, registers, now=None):
        self.registers = registers
        self.sealed = False
        self.enters = True  # False: the gauge never enters CONFIG UPDATE
        self.commands = []
        self._now = now or (lambda: 0)
        self._timed = now is not None
        self._ready_at = 0
        self._keys_from = 0
        self._keys = 0
        self._low = 0

    def write(self, reg, buf):
        if reg == CONTROL:
            assert len(buf) == 1, "over 100 kHz, the gauge only takes writes of one byte"
            self._low = buf[0]
        elif reg == CONTROL + 1:
            self._command(buf[0] << 8 | self._low)

    def _command(self, command):
        self.commands.append(command)
        self._answer(0)
        if command == _UNSEAL_KEY:
            self._key()
            return
        self._keys = 0
        if command == _STATUS:
            ready = self._now() >= self._ready_at
            self._answer(ready * _STATUS_INITCOMP | self.sealed * _STATUS_SS)
        elif command == _DEVICE_TYPE:
            self._answer(_DEVICE_ID)
        elif command == _SEALED:
            self._seal()
        elif command == _SET_CFGUPDATE:
            if self.enters and not self.sealed and self._now() >= self._ready_at:
                self._cfgupmode(True)
        elif command in _LEAVE_CFGUPDATE:
            self._cfgupmode(False)
            if command == _SOFT_RESET:
                self._soft_reset()

    def _answer(self, word):
        self.registers[CONTROL] = bytes([word & 0xFF, word >> 8])

    def _cfgupmode(self, on):
        flags = self.registers.get(FLAGS, b"\x00\x00")
        low = flags[0] | CFGUPMODE if on else flags[0] & ~CFGUPMODE
        self.registers[FLAGS] = bytes([low]) + flags[1:2]

    def _seal(self):
        self.sealed = True
        if self._timed:
            self._keys_from = self._now() + KEYS_MS

    def _key(self):
        if self._now() < self._keys_from:
            self._keys_from = self._now() + KEYS_MS
            return
        self._keys += 1
        if self._keys == 2:
            self.sealed = False

    def _soft_reset(self):
        self._seal()
        if self._timed:
            self._ready_at = self._now() + START_MS
        # The new design capacity shows, low byte first.
        first = BLOCK_DATA + _CAPACITY_OFFSET
        if self.registers.get(DATA_CLASS) == bytes([_CLASS_STATE]) and first in self.registers:
            self.registers[DESIGN_CAPACITY] = self.registers[first + 1] + self.registers[first]


def attach(i2c, address, now=None):
    """Put a Gauge behind a FakeI2C, as `i2c.gauge`."""
    raw_write = i2c.writeto_mem
    i2c.gauge = Gauge(i2c._registers, now)

    def write(addr, reg, buf, *, addrsize=8):
        raw_write(addr, reg, buf, addrsize=addrsize)
        if addr == address:
            i2c.gauge.write(reg, bytes(buf))

    i2c.writeto_mem = write
