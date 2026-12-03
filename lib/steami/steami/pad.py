from mcp23009e.const import (
    MCP23009_DIR_INPUT,
    MCP23009_DIR_OUTPUT,
    MCP23009_LOGIC_HIGH,
    MCP23009_LOGIC_LOW,
    MCP23009_NO_PULLUP,
    MCP23009_PULLUP,
)

from steami.const import PAD_P24, PAD_P25, PAD_P28, PAD_P29, Function
from steami.handle import Handle

_PADS = (PAD_P28, PAD_P29, PAD_P24, PAD_P25)


def _output(driver, gpx):
    # The latch first: the pad becomes an output already released (1), so
    # a load wired from 3V3 does not light before the first write(0).
    driver.set_olat(driver.get_olat() | (1 << gpx))
    driver.setup(gpx, MCP23009_DIR_OUTPUT)


class Pad(Handle):
    """A crocodile pad, P24, P25, P28 or P29: a GPIO of the MCP23009E, on every release.

    Pad(PAD_P24)... Any other value raises ValueError. The pads are pins of
    the expander, not of the MCU, and they use the shared driver of the
    board (Steami.mcp23009e()), the one of Buttons. A pad is an input at
    power-on. Its outputs are open-drain: write(0) sinks current to GND
    (25 mA at most), write(1) leaves the pad floating. Wire a load such as an
    LED from 3V3 to the pad. Creating it touches no hardware.
    """

    _NOUN = "pad expander"

    def __init__(self, pad):
        if pad not in _PADS:
            raise ValueError(
                "unknown pad {!r}: use PAD_P24, PAD_P25, PAD_P28 or PAD_P29".format(pad)
            )
        super().__init__(Function.PADS)
        self._pad = pad

    def set_input(self, pullup=True):
        """Make the pad an input, with the pull-up of the expander or without it.

        Calls begin() on first use; does nothing when unavailable.
        """
        self._read(
            None,
            "setup",
            self._pad,
            MCP23009_DIR_INPUT,
            MCP23009_PULLUP if pullup else MCP23009_NO_PULLUP,
        )

    def set_output(self):
        """Make the pad an output, released (1) until write(0)."""
        self._read(None, _output, self._pad)

    def read(self):
        """Level of the pad, 0 or 1; 0 when unavailable."""
        return self._read(0, "get_level", self._pad)

    def write(self, value):
        """Drive the pad to 0 (sinks current) or release it (1), after set_output().

        Does nothing on an input, nor when unavailable.
        """
        self._read(
            None, "set_level", self._pad, MCP23009_LOGIC_HIGH if value else MCP23009_LOGIC_LOW
        )
