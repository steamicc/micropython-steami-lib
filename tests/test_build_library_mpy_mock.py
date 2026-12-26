"""Mock tests of scripts/build_library_mpy.py and of the mip packages of lib/."""

import importlib.util
import json
import stat
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
LIB = ROOT / "lib"
V1AB_DRIVERS = ("apds9960", "wsen-hids", "wsen-pads")
RELEASE = "https://github.com/steamicc/micropython-steami-lib/releases/latest/download/"

_spec = importlib.util.spec_from_file_location(
    "build_library_mpy", ROOT / "scripts" / "build_library_mpy.py"
)
build = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build)

BYTECODE = b"M\x06\x00\x1f"  # .mpy v6, no native code
NATIVE = b"M\x06\x1f\x1f"  # .mpy v6, arch 7 (armv7emsp) << 2 | sub-version 3


def _valid():
    return {
        "jacdac.mpy": BYTECODE + bytes(3000),
        "jacdac_byteport.mpy": BYTECODE + bytes(1700),
        "jacdac_port_stm32wb.mpy": BYTECODE + bytes(1700),
        "jacdac_native.mpy": NATIVE + bytes(500),
        "jacdac_rgbring.mpy": BYTECODE + bytes(1000),
    }


def test_mpy_arch_mock():
    assert build.mpy_arch(BYTECODE) == 0
    assert build.mpy_arch(NATIVE) == 7


def test_check_accepts_a_valid_set_mock():
    assert build.check(_valid()) == []
    assert build.check_jacdac_size(_valid()) == []


def test_check_reports_the_base_budget_mock():
    files = _valid()
    others = sum(len(files[name]) for name in build.BASE if name != "jacdac.mpy")
    files["jacdac.mpy"] = BYTECODE + bytes(8193 - others - 4)
    [problem] = build.check_jacdac_size(files)
    assert "8192" in problem


def test_check_reports_a_module_over_budget_mock():
    files = _valid()
    files["jacdac_rgbring.mpy"] = BYTECODE + bytes(1533)
    [problem] = build.check_jacdac_size(files)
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


def test_installable_libraries_mock():
    assert [folder.name for folder in build.installable(LIB)] == sorted((*V1AB_DRIVERS, "jacdac"))


@pytest.mark.parametrize("name", [*V1AB_DRIVERS, "jacdac"])
def test_mip_package_lists_every_module_mock(name):
    folder = LIB / name
    package = folder if name == "jacdac" else folder / name.replace("-", "_")
    expected = sorted(
        str(source.relative_to(folder).with_suffix(".mpy")) for source in package.glob("*.py")
    )
    urls = json.loads((folder / "package.json").read_text())["urls"]
    assert [place for place, _ in urls] == expected
    # A release holds no folders: wsen_pads/device.mpy is wsen_pads.device.mpy there.
    assert [url for _, url in urls] == [RELEASE + place.replace("/", ".") for place in expected]


def test_no_two_files_share_an_asset_name_mock():
    names = [build.asset(p) for folder in build.installable(LIB) for p in build.places(folder)]
    assert len(names) == len(set(names))


def test_main_writes_the_assets_and_the_jacdac_zip_mock(tmp_path):
    # A stand-in for mpy-cross: a valid header, then its arguments.
    cross = tmp_path / "mpy-cross"
    cross.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "head = b'M\\x06\\x1f\\x1f' if '-march=armv7emsp' in args else b'M\\x06\\x00\\x1f'\n"
        "open(args[args.index('-o') + 1], 'wb').write(head + ' '.join(args).encode())\n"
    )
    cross.chmod(cross.stat().st_mode | stat.S_IXUSR)
    out = tmp_path / "out"
    out.mkdir()
    (out / "gone.mpy").write_bytes(b"old")
    argv = ["--mpy-cross", str(cross), "--lib", str(LIB), "--out", str(out), "--version", "v1.2.3"]
    assert build.main(argv) == 0
    expected = {build.asset(p) for folder in build.installable(LIB) for p in build.places(folder)}
    assert {path.name for path in out.glob("*.mpy")} == expected
    for name, place in (
        ("wsen_pads.device.mpy", b"wsen_pads/device.py"),
        ("jacdac.mpy", b"jacdac.py"),
        ("jacdac_native.mpy", b"jacdac_native.py"),
    ):
        assert b"-s " + place + b" " in (out / name).read_bytes()
    with zipfile.ZipFile(out / "jacdac-mpy-v1.2.3.zip") as zipped:
        assert sorted(zipped.namelist()) == sorted(build.places(LIB / "jacdac"))
