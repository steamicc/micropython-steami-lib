"""scripts/firmware_names.json against a board that runs the firmware of this commit.

Run: python -m pytest tests/test_firmware_names_hardware.py --port /dev/ttyACM0 -v
Only imports and dir(): nothing is written, nothing is switched on.
"""

import json
from pathlib import Path

import pytest

from tests.runner.mpremote_bridge import MpremoteBridge

NAMES = json.loads(
    (Path(__file__).parent.parent / "scripts" / "firmware_names.json").read_text(encoding="utf-8")
)
MODULES = ("builtins", "machine", "math", "random", "time")
# dir() also gives what any module has.
OF_ANY_MODULE = {"__class__", "__dict__", "__file__", "__name__"}


def compare(run, module):
    """(names of the board only, names of the file only), sorted."""
    there = set(run(f"import {module}\nresult = dir({module})\n")) - OF_ANY_MODULE
    if module == "builtins":
        kept = set(NAMES["python"]) - OF_ANY_MODULE
    else:
        there = {name for name in there if not name.startswith("_")}
        kept = set(NAMES["modules"][module])
    return sorted(there - kept), sorted(kept - there)


@pytest.mark.hardware
@pytest.mark.parametrize("module", MODULES)
def test_the_names_are_those_of_the_board_hardware(module, port):
    assert compare(MpremoteBridge(port=port).run_raw_script, module) == ([], [])


def test_the_comparison_mock():
    board = [*NAMES["modules"]["time"], "__name__", "_private"]
    assert compare(lambda script: board, "time") == ([], [])
    board[0] = "other"
    assert compare(lambda script: board, "time") == (["other"], [NAMES["modules"]["time"][0]])
    assert compare(lambda script: NAMES["python"], "builtins") == ([], [])
