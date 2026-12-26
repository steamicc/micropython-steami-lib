"""Where the hardware of the Jacdac library may be."""

import re
import sys
from pathlib import Path

from tests.fake_machine.jacdac_line import cleanup_jacdac, load_jacdac

LIB = Path(__file__).parent.parent / "lib" / "jacdac"


def _code(name):
    """The source without its comments."""
    return re.sub(r"#.*", "", (LIB / name).read_text(encoding="utf-8"))


def test_the_bus_and_the_byte_base_hold_no_hardware_mock():
    for name in ("jacdac.py", "jacdac_byteport.py"):
        found = re.findall(
            r"\bmachine\b|\bPin\b|\bmem32\b|\bTimer\b|\b0x[0-9A-Fa-f]{8}\b", _code(name)
        )
        assert [word for word in found if word != "0x1FA4C95A"] == [], name  # a service class


def test_only_the_native_file_holds_native_code_mock():
    """The simulator of the editor leaves this file out, and refuses viper anywhere else."""
    viper = [p.name for p in LIB.glob("*.py") if "@micropython." in p.read_text(encoding="utf-8")]
    assert viper == ["jacdac_native.py"]


def test_the_byte_base_declares_what_its_ports_set_mock():
    """The editor checks the drivers too: an attribute declared nowhere is an error there."""
    load_jacdac()
    try:
        base = sys.modules["jacdac_byteport"]
        assert base.BytePort._find_end is base.frame_end
        assert "_uart" in base.BytePort.__annotations__
    finally:
        cleanup_jacdac()
