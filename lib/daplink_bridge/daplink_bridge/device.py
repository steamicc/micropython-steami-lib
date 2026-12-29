import struct
from time import sleep_ms, ticks_diff, ticks_ms

from micropython import const

from daplink_bridge.const import (
    CMD_GET_VERSION,
    CMD_READ_SECTOR,
    CONFIG_SIZE,
    DAPLINK_BRIDGE_DEFAULT_ADDR,
    MAX_WRITE_CHUNK,
    REG_STATUS,
    SECTOR_SIZE,
    STATUS_VERSION,
    VERSION_MARK,
)

# Commands — bridge level
_CMD_WHO_AM_I = const(0x01)
_CMD_WRITE_CONFIG = const(0x30)
_CMD_READ_CONFIG = const(0x31)
_CMD_CLEAR_CONFIG = const(0x32)

# Registers
_REG_ERROR = const(0x81)

# Status register bits
_STATUS_BUSY = const(0x80)

# CMD_GET_VERSION answer: VERSION_MARK, then release and date (uint32 little-endian)
_VERSION_SIZE = const(12)

# Config zone probe timings (ms)
_PROBE_TIMEOUT_MS = const(500)
_PROBE_SETTLE_MS = const(150)

# Reads of ERROR that follow a config command, which runs in one step
# (see DaplinkBridge._command_error)
_CONFIG_ERROR_READS = const(3)


class DaplinkBridge(object):
    """Low-level I2C bridge to the STM32F103 DAPLink interface."""

    def __init__(self, i2c: "I2C", address: int = DAPLINK_BRIDGE_DEFAULT_ADDR) -> None:
        self.i2c = i2c
        self.address = address
        self._buffer_1 = bytearray(1)
        # None = not probed yet, then True / False (see has_config_zone).
        self._config_zone = None
        # None = not read yet, False = firmware without GET_VERSION,
        # else (release, date) (see firmware_version).
        self._version = None

    # --------------------------------------------------
    # Low level I2C
    # --------------------------------------------------

    def _read_reg(self, reg, n=1):
        """Read n bytes from register."""
        if n == 1:
            self.i2c.readfrom_mem_into(self.address, reg, self._buffer_1)
            return self._buffer_1[0]
        return self.i2c.readfrom_mem(self.address, reg, n)

    def _write_reg(self, reg, data):
        """Write data bytes to register."""
        self.i2c.writeto_mem(self.address, reg, data)

    def _write_cmd(self, cmd):
        """Write a single command byte (no payload)."""
        self._buffer_1[0] = cmd
        self.i2c.writeto(self.address, self._buffer_1)

    def _writeto(self, data):
        """Write raw data frame to the bridge."""
        self.i2c.writeto(self.address, data)

    def _readfrom(self, n):
        """Read n raw bytes from the bridge."""
        return self.i2c.readfrom(self.address, n)

    # --------------------------------------------------
    # Device identification
    # --------------------------------------------------

    def device_id(self) -> int:
        """Read WHO_AM_I register. Expected: 0x4C."""
        return self._read_reg(_CMD_WHO_AM_I)

    def firmware_version(self) -> tuple[int, int] | None:
        """Return the DAPLink firmware version as (release, date), or None.

        release is the N of the YYYY-MM-DD.N release name and date is
        YYYYMMDD, both ints; (0, 0) is a local build. None means a firmware
        without the version command, or a bridge that did not answer. A
        known result is cached; a bridge that did not answer (bus error,
        busy, bad answer) is asked again at the next call.
        """
        if self._version is None:
            result = self._read_version()
            if result is None:
                return None
            self._version = result
        return self._version or None

    def firmware_release_name(self) -> str | None:
        """Return the DAPLink release name 'YYYY-MM-DD.N', 'dev', or None.

        'dev' is a local build (release 0). None has the meaning it has
        for firmware_version().
        """
        version = self.firmware_version()
        if version is None:
            return None
        release, date = version
        if release == 0:
            return "dev"
        return "{:04d}-{:02d}-{:02d}.{}".format(
            date // 10000, date // 100 % 100, date % 100, release
        )

    def _read_version(self):
        """Read the version: (release, date), False if absent, None if unknown.

        Firmwares without GET_VERSION ignore it and then hold the bus on
        the next read, so it is only sent when an idle STATUS announces it
        (STATUS_VERSION). A mute bridge reads 0xFF: BUSY rules it out.
        """
        try:
            status = self._wait_busy(_PROBE_TIMEOUT_MS)
            if not status & STATUS_VERSION:
                return False
            data = self._read_reg(CMD_GET_VERSION, _VERSION_SIZE)
        except OSError:
            return None
        if len(data) != _VERSION_SIZE or data[:4] != VERSION_MARK:
            return None
        return struct.unpack_from("<II", data, 4)

    # --------------------------------------------------
    # Status and error registers
    # --------------------------------------------------

    def _status(self):
        """Read raw status register."""
        return self._read_reg(REG_STATUS)

    def _error(self):
        """Read raw error register."""
        return self._read_reg(_REG_ERROR)

    def read_error(self) -> int:
        """Read the error register, which clears it.

        Return the raw byte: test it with ERROR_BAD_PARAM and
        ERROR_CMD_FAILED from daplink_bridge.const. Raises OSError if the
        bridge does not answer.
        """
        return self._error()

    def busy(self) -> bool:
        """Return True if bridge is busy."""
        return bool(self._status() & _STATUS_BUSY)

    def _wait_busy(self, timeout_ms=30000):
        """Poll busy bit until clear and return the idle status.

        Raises OSError on timeout. The time spent in the reads counts: the
        DAPLink chip may hold one for 500 ms or more, then answer 0xFF.
        """
        start = ticks_ms()
        while True:
            status = self._status()
            if not status & _STATUS_BUSY:
                return status
            if ticks_diff(ticks_ms(), start) >= timeout_ms:
                raise OSError("DAPLink bridge busy timeout")
            sleep_ms(5)

    def _start_command(self):
        """Wait until the bridge is idle and forget the errors of past commands."""
        self._wait_busy()
        self._error()

    def _command_error(self, reads):
        """Wait for the end of the write command just sent and return its error bits.

        The chip clears the "command failed" bit at every command, STATUS
        included, so ERROR is read first. The chip answers a read at its next
        30 ms tick, and runs one step of the command at each tick: reads is the
        last step that can fail, plus 2. All the errors are then known,
        however slow the chip is. 0xFF is not an error but a chip that took
        more than 500 ms to answer.
        """
        result = 0
        for _ in range(reads):
            err = self._error()
            if err != 0xFF:
                result |= err
        self._wait_busy()
        return result

    # --------------------------------------------------
    # Config zone (1 KB persistent storage in F103 internal flash)
    # --------------------------------------------------

    def has_config_zone(self) -> bool:
        """Return True if the DAPLink firmware has the config zone.

        Firmwares without the zone lock up on the config commands, so
        call this before using them. The probe runs once and its result
        is cached. A bridge that cannot be probed (busy, no answer)
        returns False without caching, so the next call probes again.
        """
        if self._config_zone is None:
            result = self._probe_config_zone()
            if result is not None:
                self._config_zone = result
            return bool(result)
        return self._config_zone

    def _probe_config_zone(self):
        """Probe the config zone: True, False, or None if unknown.

        Ask for flash sector 0 with a 2-byte sector number. Firmwares
        without the zone only handle a 1-byte number and flag the
        request as failed; newer ones read it without error. Firmwares
        that announce GET_VERSION (STATUS_VERSION) all have the zone, so
        they need no probe.
        """
        try:
            if self._wait_busy(_PROBE_TIMEOUT_MS) & STATUS_VERSION:
                return True
            self._error()  # reading the error register clears it
            self._write_reg(CMD_READ_SECTOR, b"\x00\x00")
            # The failure is only visible in the error register until the
            # next command, so read it before anything else, then check
            # that the bridge is idle (the command has run).
            sleep_ms(_PROBE_SETTLE_MS)
            err = self._error()
            status = self._status()
            if status & _STATUS_BUSY:
                self._wait_busy(_PROBE_TIMEOUT_MS)
                return None
        except OSError:
            return None
        return err == 0

    def clear_config(self) -> None:
        """Erase the 1 KB config zone."""
        self._start_command()
        self._write_cmd(_CMD_CLEAR_CONFIG)
        # The chip holds the bus during the erase: longer than the default
        # timeout of the bus (50 ms) if it is asked something then.
        sleep_ms(100)
        err = self._command_error(_CONFIG_ERROR_READS)
        if err:
            raise OSError("DAPLink config clear error: 0x{:02X}".format(err))

    def write_config(self, data: bytes | bytearray | memoryview | str, offset: int = 0) -> None:
        """Write data to the config zone at the given offset.

        Args:
            data: bytes or str to store.
            offset: byte offset within the config zone (0-1023).

        Raises OSError at the first block that is not written.
        """
        if isinstance(data, str):
            data = data.encode()
        length = len(data)
        if offset < 0 or offset >= CONFIG_SIZE:
            raise ValueError("offset out of range: {}".format(offset))
        if offset + length > CONFIG_SIZE:
            raise ValueError("data exceeds config zone boundary")
        buf = bytearray(MAX_WRITE_CHUNK + 2)
        max_payload = len(buf) - 4
        buf[0] = _CMD_WRITE_CONFIG
        pos = 0
        self._start_command()
        while pos < length:
            chunk_len = min(max_payload, length - pos)
            cur_offset = offset + pos
            buf[1] = (cur_offset >> 8) & 0xFF
            buf[2] = cur_offset & 0xFF
            buf[3] = chunk_len
            buf[4 : 4 + chunk_len] = data[pos : pos + chunk_len]
            for i in range(4 + chunk_len, len(buf)):
                buf[i] = 0
            self.i2c.writeto(self.address, buf)
            sleep_ms(50)
            err = self._command_error(_CONFIG_ERROR_READS)
            if err:
                raise OSError("DAPLink config write error: 0x{:02X}".format(err))
            pos += chunk_len

    def read_config(self) -> bytes:
        """Read config zone content.

        Returns:
            bytes: config data up to first 0xFF, or b'' if empty.
        """
        result = bytearray()
        for page_offset in range(0, CONFIG_SIZE, SECTOR_SIZE):
            self._wait_busy()
            hi = (page_offset >> 8) & 0xFF
            lo = page_offset & 0xFF
            self._write_reg(_CMD_READ_CONFIG, bytes([hi, lo]))
            sleep_ms(100)
            data = self.i2c.readfrom(self.address, SECTOR_SIZE)
            for i in range(SECTOR_SIZE):
                if data[i] == 0xFF:
                    return bytes(result)
                result.append(data[i])
        return bytes(result)
