from time import sleep_ms, ticks_diff, ticks_ms

from steami.board import Steami
from steami.const import Function
from steami.handle import Handle

# A full erase of the W25Q64JV takes about 20 s (typical timing); as Arduino
# DAPLINK_FLASH_CLEAR_TIMEOUT_MS.
_CLEAR_TIMEOUT_MS = 300000
_ERASED = 0xFF


def _call(flash, method, *args):
    getattr(flash, method)(*args)
    return True


def _wait_ready(bridge, timeout_ms):
    # The DAPLink chip does nothing else during the erase: a status read that
    # gets no answer counts as busy, as Arduino SteamiDaplinkBridge::busy().
    start = ticks_ms()
    while True:
        try:
            if not bridge.busy():
                return True
        except OSError:
            pass
        if ticks_diff(ticks_ms(), start) >= timeout_ms:
            return False
        sleep_ms(5)


def _clear(flash):
    # As Arduino SteamiDaplinkFlash::clearFlash(): erase, wait for the end of
    # the erase, then check that the file is empty, since CLEAR_FLASH
    # reports no error.
    flash.clear_flash()
    if not _wait_ready(Steami.daplink_bridge(), _CLEAR_TIMEOUT_MS):
        return False
    return _is_empty(flash)


def _is_empty(flash):
    return flash.read_sector(0)[0] == _ERASED


class UsbFile(Handle):
    """The file of the STeaMi USB drive: the DAPLink chip and its flash, on every release.

    The DAPLink chip keeps one user file in its external flash (W25Q64JV, 8 MB)
    and shows it on the USB drive of the board, with the name and the size
    it had when the chip started: unplug the USB cable and the battery, then
    plug the board back in, to see what was written. Uses the shared drivers
    of the board, Steami.daplink_bridge() and Steami.daplink_flash(). Creating
    it touches no hardware.

    set_name(), write_line() and clear() change the board: they write to the
    flash of the DAPLink chip, which keeps it after a reset or a power cycle.
    Writing takes about 6 ms per byte. Each returns True once done, False
    when the bridge does not answer or the write failed (flash full, erase
    not confirmed).
    """

    _NOUN = "bridge"
    _HINT = "Check the board or update its DAPLink firmware."

    def __init__(self) -> None:
        super().__init__(Function.USB_FILE)

    def _driver(self):
        # The flash driver, on the bridge the function claimed.
        if super()._driver() is None:
            return None
        return Steami.daplink_flash()

    def set_name(self, name: str, ext: str = "CSV") -> bool:
        """Name the file, in 8.3 form: up to 8 then 3 characters, upper-cased.

        Writes the name to the flash of the DAPLink chip; the content is kept.
        Calls begin() on first use.
        """
        return self._read(False, _call, "set_filename", name, ext)

    def write_line(self, text: str) -> bool:
        """Append text and a newline to the file (about 6 ms per byte)."""
        return self._read(False, _call, "write_line", text)

    def is_empty(self) -> bool:
        """True when the file holds nothing, False otherwise or without bridge.

        Reads the start of the file: useful to write a header only once.
        """
        return self._read(False, _is_empty)

    def clear(self) -> bool:
        """Erase the content of the file (the whole flash); the config zone is kept.

        Waits for the end of the erase (the DAPLink chip erases 64 KB at a
        time: about 0.4 s for a small file, about 20 s for a full flash, 5 min
        at most), then reads the start of the file back. True once it reads
        erased, False when the bridge does not answer, the erase did not end
        in time, or the file is not empty.
        """
        return self._read(False, _clear)
