"""Mock tests of scripts/build_jacdac_mpy.py and of the mip package of lib/jacdac."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).parent.parent
JACDAC = ROOT / "lib" / "jacdac"
RELEASE = "https://github.com/steamicc/micropython-steami-lib/releases/latest/download/"

_spec = importlib.util.spec_from_file_location(
    "build_jacdac_mpy", ROOT / "scripts" / "build_jacdac_mpy.py"
)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

BYTECODE = b"M\x06\x00\x1f"  # .mpy v6, no native code
NATIVE = b"M\x06\x1f\x1f"  # .mpy v6, arch 7 (armv7emsp) << 2 | sub-version 3


def _valid():
    return {
        "jacdac.mpy": BYTECODE + bytes(3000),
        "jacdac_native.mpy": NATIVE + bytes(500),
        "jacdac_rgbring.mpy": BYTECODE + bytes(1000),
    }


def test_mpy_arch_mock():
    assert build.mpy_arch(BYTECODE) == 0
    assert build.mpy_arch(NATIVE) == 7


def test_check_accepts_a_valid_set_mock():
    assert build.check(_valid()) == []


def test_check_reports_the_base_budget_mock():
    files = _valid()
    files["jacdac.mpy"] = BYTECODE + bytes(7169 - len(files["jacdac_native.mpy"]) - 4)
    [problem] = build.check(files)
    assert "7168" in problem


def test_check_reports_a_module_over_budget_mock():
    files = _valid()
    files["jacdac_rgbring.mpy"] = BYTECODE + bytes(1533)
    [problem] = build.check(files)
    assert "jacdac_rgbring.mpy" in problem and "1536" in problem


def test_check_reports_native_code_in_a_bytecode_file_mock():
    files = _valid()
    files["jacdac_rgbring.mpy"] = NATIVE + bytes(10)
    [problem] = build.check(files)
    assert "jacdac_rgbring.mpy" in problem


def test_check_reports_a_native_file_without_native_code_mock():
    files = _valid()
    files["jacdac_native.mpy"] = BYTECODE + bytes(10)
    [problem] = build.check(files)
    assert "jacdac_native.mpy" in problem


def test_check_reports_a_file_that_is_not_mpy_v6_mock():
    files = _valid()
    files["jacdac_rgbring.mpy"] = b"M\x05\x00\x1f"
    [problem] = build.check(files)
    assert "jacdac_rgbring.mpy" in problem


def test_mip_package_lists_every_module_mock():
    package = json.loads((JACDAC / "package.json").read_text())
    sources = sorted(p.stem for p in JACDAC.glob("*.py"))
    assert [dest for dest, _ in package["urls"]] == [s + ".mpy" for s in sources]
    assert [url for _, url in package["urls"]] == [RELEASE + s + ".mpy" for s in sources]
