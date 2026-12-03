from steami.board import Steami
from steami.const import Function
from steami.handle import Handle


def _call(flash, method, *args):
    getattr(flash, method)(*args)
    return True


class UsbFile(Handle):
    """The file of the STeaMi USB drive: the DAPLink chip and its flash, on every release.

    The DAPLink chip keeps one user file in its external flash (W25Q64JV, 8 MB)
    and shows it on the USB drive of the board: unplug and replug the board
    to see what was written. Uses the shared drivers of the board,
    Steami.daplink_bridge() and Steami.daplink_flash(). Creating it touches no
    hardware.

    set_name(), write_line() and clear() change the board: they write to the
    flash of the DAPLink chip, which keeps it after a reset or a power cycle.
    Writing takes about 6 ms per byte. Each returns True once done, False
    when the bridge does not answer or the write failed (flash full).
    """

    _NOUN = "bridge"
    _HINT = "Check the board or update its DAPLink firmware."

    def __init__(self):
        super().__init__(Function.USB_FILE)

    def _driver(self):
        # The flash driver, on the bridge the function claimed.
        if super()._driver() is None:
            return None
        return Steami.daplink_flash()

    def set_name(self, name, ext="CSV"):
        """Name the file, in 8.3 form: up to 8 then 3 characters, upper-cased.

        Writes the name to the flash of the DAPLink chip; the content is kept.
        Calls begin() on first use.
        """
        return self._read(False, _call, "set_filename", name, ext)

    def write_line(self, text):
        """Append text and a newline to the file (about 6 ms per byte)."""
        return self._read(False, _call, "write_line", text)

    def clear(self):
        """Erase the content of the file (the whole flash); the config zone is kept.

        Returns at once: the DAPLink chip erases its flash meanwhile, and the
        next write waits for the end of the erase.
        """
        return self._read(False, _call, "clear_flash")
