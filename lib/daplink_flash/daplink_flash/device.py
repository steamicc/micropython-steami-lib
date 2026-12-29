from time import sleep_ms

from micropython import const

from daplink_flash.const import (
    CMD_READ_SECTOR,
    EXT_LEN,
    FILENAME_LEN,
    MAX_SECTORS,
    MAX_WRITE_CHUNK,
    SECTOR_SIZE,
)

# Commands — flash level
_CMD_SET_FILENAME = const(0x03)
_CMD_GET_FILENAME = const(0x04)
_CMD_CLEAR_FLASH = const(0x10)
_CMD_WRITE_DATA = const(0x11)

# Reads of ERROR that follow a WRITE_DATA: its third step can still fail, when
# the data crosses a page of the flash (see DaplinkBridge._command_error)
_WRITE_ERROR_READS = const(5)


class DaplinkFlash(object):
    """High-level flash file operations via the DAPLink bridge."""

    def __init__(self, bridge: "DaplinkBridge") -> None:
        self._bridge = bridge

    # --------------------------------------------------
    # Filename management
    # --------------------------------------------------

    def set_filename(self, name: str, ext: str) -> None:
        """Set 8.3 filename. name: max 8 chars, ext: max 3 chars.

        Raises OSError when the DAPLink chip refuses the name (a space first,
        or one of "*+,./:;<=>?[\\]|) or does not store it.
        """
        self._bridge._start_command()
        n = name.upper().encode("ascii")[:FILENAME_LEN]
        e = ext.upper().encode("ascii")[:EXT_LEN]
        padded = n + b" " * (FILENAME_LEN - len(n)) + e + b" " * (EXT_LEN - len(e))
        self._bridge._write_reg(_CMD_SET_FILENAME, padded)
        self._bridge._wait_busy()
        err = self._bridge._error()
        if err:
            raise OSError("DAPLink filename error: 0x{:02X}".format(err))
        # The STATUS reads above clear the error of a failed write: read back.
        if bytes(self._read_filename()) != padded:
            raise OSError("DAPLink filename not stored")

    def get_filename(self) -> tuple[str, str]:
        """Read current filename. Returns (name, ext) tuple, stripped."""
        raw = self._read_filename()
        name = bytes(raw[:FILENAME_LEN]).decode().rstrip()
        ext = bytes(raw[FILENAME_LEN:]).decode().rstrip()
        return (name, ext)

    def _read_filename(self):
        """Read the 11 bytes of the filename, padded with spaces."""
        self._bridge._wait_busy()
        return self._bridge._read_reg(_CMD_GET_FILENAME, FILENAME_LEN + EXT_LEN)

    # --------------------------------------------------
    # Flash operations
    # --------------------------------------------------

    def clear_flash(self) -> None:
        """Erase entire flash memory."""
        self._bridge._wait_busy()
        self._bridge._write_cmd(_CMD_CLEAR_FLASH)

    def write(self, data: bytes | bytearray | memoryview | str) -> int:
        """Append data to current file. data: bytes or str.

        Returns the number of bytes written. Raises OSError at the first
        block that is not written: the blocks before it stay in the file.
        """
        if isinstance(data, str):
            data = data.encode()
        offset = 0
        length = len(data)
        buf = bytearray(MAX_WRITE_CHUNK + 2)
        buf[0] = _CMD_WRITE_DATA
        self._bridge._start_command()
        while offset < length:
            chunk_len = min(MAX_WRITE_CHUNK, length - offset)
            buf[1] = chunk_len
            buf[2 : 2 + chunk_len] = data[offset : offset + chunk_len]
            for i in range(2 + chunk_len, len(buf)):
                buf[i] = 0
            self._bridge._writeto(buf)
            err = self._bridge._command_error(_WRITE_ERROR_READS)
            if err:
                raise OSError("DAPLink Flash write error: 0x{:02X}".format(err))
            offset += chunk_len
        return length

    def write_line(self, text: str) -> int:
        """Append text + newline to current file."""
        return self.write(text + "\n")

    # --------------------------------------------------
    # Read operations
    # --------------------------------------------------

    def read_sector(self, sector: int) -> bytes:
        """Read a 256-byte sector from flash.

        Args:
            sector: sector number (0-32751).

        Returns:
            bytes: 256 bytes of data.

        Raises ValueError for another sector, and OSError when the DAPLink
        firmware is too old to read sectors or the bridge does not answer.
        """
        # The DAPLink chip prepares no answer to a request it refuses. After
        # 500 ms it sends a single 0xFF: reading 256 bytes could then leave
        # the bus stuck, so such a request is never sent.
        if not 0 <= sector < MAX_SECTORS:
            raise ValueError("sector out of range: {}".format(sector))
        self._bridge._wait_busy()
        # Firmwares without the config zone refuse 2-byte sector numbers.
        if not self._bridge.has_config_zone():
            raise OSError("DAPLink firmware too old or bridge not answering")
        self._bridge._write_reg(CMD_READ_SECTOR, bytes([sector >> 8, sector & 0xFF]))
        sleep_ms(200)
        return self._bridge._readfrom(SECTOR_SIZE)

    def read(self, length: int | None = None) -> bytes:
        """Read file content from flash.

        Args:
            length: max bytes to read. If None, reads until first 0xFF.

        Returns:
            bytes: file content.
        """
        if length is not None and length <= 0:
            return b""
        result = bytearray()
        sector = 0
        while sector < MAX_SECTORS:
            data = self.read_sector(sector)
            for i in range(SECTOR_SIZE):
                if length is not None:
                    result.append(data[i])
                    if len(result) >= length:
                        return bytes(result)
                else:
                    if data[i] == 0xFF:
                        return bytes(result)
                    result.append(data[i])
            sector += 1
        return bytes(result)
