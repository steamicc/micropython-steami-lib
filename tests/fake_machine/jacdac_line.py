"""Load the jacdac library on CPython, with fakes for the board.

load_jacdac() puts lib/jacdac on sys.path, installs a fake `machine` and the
`micropython` stub, gives `time` the MicroPython tick functions, and imports
`jacdac` fresh. With native=False, importing `jacdac_native` raises the
ValueError MicroPython raises for a .mpy file built for another firmware.
"""

import importlib
import importlib.abc
import importlib.util
import sys
import time
import types
from pathlib import Path

from tests.fake_machine import FakePin, micropython_stub

LIB = Path(__file__).parent.parent.parent / "lib" / "jacdac"
MODULES = ("jacdac", "jacdac_native", "jacdac_lightsensor", "jacdac_rgbring")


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


def load_jacdac(native=True):
    """Import a fresh `jacdac` on CPython and return it."""
    cleanup_jacdac()
    fake_machine = types.ModuleType("machine")
    fake_machine.Pin = FakePin
    sys.modules["machine"] = fake_machine
    sys.modules["micropython"] = micropython_stub
    _tick_functions()
    sys.path.insert(0, str(LIB))
    if not native:
        sys.meta_path.insert(0, _IncompatibleNative())
    return importlib.import_module("jacdac")
