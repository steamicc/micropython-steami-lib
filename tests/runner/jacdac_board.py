"""The board under test in the Jacdac tests: how it gets the library, and how long it may take.

The board is a STeaMi running the sources of lib/jacdac by default. Two options of pytest
change that, for another board or to try an installed package:

- `--jacdac-installed`: the library is already on the board (`mpremote mip install ...`),
  nothing is mounted;
- `--jacdac-timeout SECONDS`: the time given to each script, for a slower board.
"""

from pathlib import Path

import pytest

from tests.runner.mpremote_bridge import MpremoteBridge

JACDAC = Path(__file__).parent.parent.parent / "lib" / "jacdac"
STM32_PORT = "jacdac_port_stm32wb"


class JacdacBoard:
    """Runs scripts that use lib/jacdac on the board under test."""

    def __init__(self, bridge, installed=False, timeout=None):
        self._bridge = bridge
        self._mount_dir = None if installed else JACDAC
        self._timeout = timeout
        self._port_name = None

    @classmethod
    def from_options(cls, config):
        return cls(
            MpremoteBridge(port=config.getoption("--port")),
            installed=config.getoption("--jacdac-installed"),
            timeout=config.getoption("--jacdac-timeout"),
        )

    def run(self, script):
        """Run a script and return its `result`."""
        return self._bridge.run_raw_script(
            script, mount_dir=self._mount_dir, timeout=self._timeout or 30
        )

    def stream(self, script, on_line):
        """Like run(), with `on_line` called for each printed line."""
        return self._bridge.run_raw_script_streaming(
            script, on_line, mount_dir=self._mount_dir, timeout=self._timeout or 60
        )

    def port_name(self):
        """The module of the port the library chose on this board."""
        if self._port_name is None:
            self._port_name = self.run("import jacdac\nresult = jacdac._port.__name__\n")
        return self._port_name

    def need_stm32_port(self):
        """Skip a test of the code of the STeaMi's port on a board that runs another one."""
        if self.port_name() != STM32_PORT:
            pytest.skip(f"only for {STM32_PORT}, this board runs {self.port_name()}")
