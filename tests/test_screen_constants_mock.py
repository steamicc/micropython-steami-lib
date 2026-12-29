"""The boot screen writes the screen constants again: they must stay the same.

A private constant (``_NAME = const(...)``) takes no room in the flash, but
another module cannot import it. ``steami/_boot.py`` therefore has its own copy
of the commands and delays of ``gc9a01/device.py`` and ``ssd1327/device.py``.
"""

import ast
from pathlib import Path

import pytest

LIB = Path(__file__).parent.parent / "lib"
BOOT = LIB / "steami" / "steami" / "_boot.py"
SCREENS = ("gc9a01", "ssd1327")


def constants(path):
    """The ``NAME = const(<number>)`` of a file, without the leading underscore."""
    found = {}
    for node in ast.parse(path.read_text()).body:
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and getattr(node.value.func, "id", None) == "const"
            and isinstance(node.value.args[0], ast.Constant)
        ):
            found[node.targets[0].id.lstrip("_")] = node.value.args[0].value
    return found


def screen_constants(screen):
    folder = LIB / screen / screen
    return constants(folder / "const.py") | constants(folder / "device.py")


@pytest.mark.parametrize("screen", SCREENS)
def test_boot_screen_has_the_constants_of_the_driver(screen):
    boot = constants(BOOT)
    driver = screen_constants(screen)
    common = boot.keys() & driver.keys()
    assert len(common) >= 9
    assert {n: boot[n] for n in common} == {n: driver[n] for n in common}


def test_every_boot_command_comes_from_a_driver():
    known = screen_constants("gc9a01") | screen_constants("ssd1327")
    own = {n for n in constants(BOOT) if not n.startswith(("V1C_", "V1AB_"))}
    assert own <= known.keys()
