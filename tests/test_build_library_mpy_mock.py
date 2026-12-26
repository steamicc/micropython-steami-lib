"""Mock tests of scripts/build_library_mpy.py and of the mip packages of lib/."""

import importlib.util
import json
import re
import stat
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
LIB = ROOT / "lib"
DRIVERS = sorted(p.parent.name for p in LIB.glob("*/manifest.py") if p.parent.name != "jacdac")
GITHUB = "github:steamicc/micropython-steami-lib/lib/"
FROZEN_PORTS = {"microbit"}  # its firmware loads no .mpy file: the library is in it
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
    others = sum(
        len(files[name]) for name in files if build.in_base(name) and name != "jacdac.mpy"
    )
    files["jacdac.mpy"] = BYTECODE + bytes(10753 - others - 4)
    [problem] = build.check_jacdac_size(files)
    assert "10752" in problem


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


def test_every_driver_is_installable_mock():
    assert len(DRIVERS) >= 17
    assert [folder.name for folder in build.installable(LIB)] == sorted((*DRIVERS, "jacdac"))


def _viper_assets():
    """The files whose native code needs -march."""
    return {
        build.asset(place)
        for folder in build.installable(LIB)
        for place in build.all_places(folder)
        if re.search(
            r"^ *@micropython\.(viper|native|asm_)",
            (folder / place).with_suffix(".py").read_text(encoding="utf-8"),
            re.M,
        )
    }


def test_the_native_files_are_those_with_viper_mock():
    # jacdac_native is frozen on the STeaMi: only the package of another port would list it.
    assert set(build.NATIVE) == _viper_assets() | {"jacdac_native.mpy"}


def _dependencies(name):
    """The libraries of lib/ that mip installs with a library, by its deps."""
    found = set()
    package = json.loads((LIB / name / "package.json").read_text(encoding="utf-8"))
    for url, branch in package.get("deps", []):
        assert branch == "main"  # mip reads the package.json of this branch
        assert url.startswith(GITHUB)
        dependency = url[len(GITHUB) :]
        found |= {dependency, *_dependencies(dependency)}
    return found


@pytest.mark.parametrize("name", DRIVERS)
def test_mip_installs_what_a_driver_imports_mock(name):
    modules = {driver.replace("-", "_"): driver for driver in DRIVERS}
    imported = set()
    for source in (LIB / name / name.replace("-", "_")).glob("*.py"):
        text = source.read_text(encoding="utf-8")
        imported.update(re.findall(r"^ *(?:from|import) (\w+)", text, re.M))
        # The table of the drivers that steami imports by name.
        imported.update(re.findall(r'^    Chip\.\w+: \("(\w+)", "\w+"\)', text, re.M))
    wanted = {modules[module] for module in imported if module in modules} - {name}
    assert wanted <= _dependencies(name)


def test_the_bridge_comes_with_the_drivers_that_take_it_mock():
    # DaplinkFlash(bridge) and SteamiConfig(bridge): given by the program, not imported.
    for name in ("daplink_flash", "steami_config"):
        assert _dependencies(name) == {"daplink_bridge"}


def _jacdac_files(port, folder=LIB / "jacdac"):
    """What a board installs: every module, its port, and the files this port imports."""
    source = (folder / f"jacdac_port_{port}.py").read_text(encoding="utf-8")
    manifest = (folder / "manifest.py").read_text(encoding="utf-8")
    frozen = set(re.findall(r'module\("(\w+)\.py"\)', manifest))
    names = []
    for stem in sorted(path.stem for path in folder.glob("*.py")):
        if stem == "manifest" or (port == "stm32wb" and stem in frozen):  # in the firmware
            continue
        if stem.startswith("jacdac_port_"):
            kept = stem == f"jacdac_port_{port}"
        elif stem.startswith(("jacdac_native", "jacdac_byteport")):
            kept = re.search(rf"^ *(from|import) {stem}\b", source, re.M) is not None
        else:
            kept = True
        if kept:
            names.append(f"{stem}.mpy")
    return names


def test_each_jacdac_port_has_its_package_mock():
    """package.json for the STeaMi, package-<port>.json for another one."""
    folder = LIB / "jacdac"
    ports = {path.stem[len("jacdac_port_") :] for path in folder.glob("jacdac_port_*.py")}
    ports -= FROZEN_PORTS
    packages = {"stm32wb": folder / "package.json"}
    packages.update((port, folder / f"package-{port}.json") for port in ports - {"stm32wb"})
    assert build.packages(folder) == [
        packages["stm32wb"],
        *sorted(path for port, path in packages.items() if port != "stm32wb"),
    ]
    for port, package in packages.items():
        assert build.places(package) == _jacdac_files(port)
        urls = json.loads(package.read_text(encoding="utf-8"))["urls"]
        assert urls == [[place, RELEASE + build.asset(place)] for place in build.places(package)]


@pytest.mark.parametrize("name", [*DRIVERS, "jacdac"])
def test_mip_package_lists_every_module_mock(name):
    folder = LIB / name
    if name == "jacdac":
        expected = _jacdac_files("stm32wb")
    else:
        sources = (folder / name.replace("-", "_")).glob("*.py")
        expected = sorted(str(s.relative_to(folder).with_suffix(".mpy")) for s in sources)
    urls = json.loads((folder / "package.json").read_text())["urls"]
    assert [place for place, _ in urls] == expected
    # A release holds no folders: wsen_pads/device.mpy is wsen_pads.device.mpy there.
    assert [url for _, url in urls] == [RELEASE + place.replace("/", ".") for place in expected]


def test_no_two_files_share_an_asset_name_mock():
    names = [build.asset(p) for folder in build.installable(LIB) for p in build.all_places(folder)]
    assert len(names) == len(set(names))


def _fake_mpy_cross(tmp_path):
    """A stand-in for mpy-cross: a valid header, then its arguments."""
    cross = tmp_path / "mpy-cross"
    cross.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        f"archs = {dict(build.NATIVE.values())!r}\n"
        "march = [a[len('-march='):] for a in args if a.startswith('-march=')]\n"
        "head = bytes((77, 6, archs[march[0]] << 2 | 3 if march else 0, 31))\n"
        "open(args[args.index('-o') + 1], 'wb').write(head + ' '.join(args).encode())\n"
    )
    cross.chmod(cross.stat().st_mode | stat.S_IXUSR)
    return cross


def test_main_writes_the_assets_and_the_jacdac_zip_mock(tmp_path):
    cross = _fake_mpy_cross(tmp_path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "gone.mpy").write_bytes(b"old")
    argv = ["--mpy-cross", str(cross), "--lib", str(LIB), "--out", str(out), "--version", "v1.2.3"]
    assert build.main(argv) == 0
    expected = {
        build.asset(p) for folder in build.installable(LIB) for p in build.all_places(folder)
    }
    assert {path.name for path in out.glob("*.mpy")} == expected
    for name, place in (
        ("wsen_pads.device.mpy", b"wsen_pads/device.py"),
        ("jacdac_rgbring.mpy", b"jacdac_rgbring.py"),
    ):
        assert b"-s " + place + b" " in (out / name).read_bytes()
    with zipfile.ZipFile(out / "jacdac-mpy-v1.2.3.zip") as zipped:
        assert sorted(zipped.namelist()) == sorted(build.places(LIB / "jacdac" / "package.json"))


def _library_with_two_ports(tmp_path, port_size):
    """A small jacdac library with a second port, over frames: no byteport, no native code."""
    folder = tmp_path / "lib" / "jacdac"
    folder.mkdir(parents=True)
    common = ["jacdac.mpy", "jacdac_slider.mpy"]
    steami = [*common, "jacdac_byteport.mpy", "jacdac_native.mpy", "jacdac_port_stm32wb.mpy"]
    other = [*common, "jacdac_port_other.mpy"]
    for name in {*steami, *other}:
        (folder / name).with_suffix(".py").write_text("")
    for package, names in (("package.json", steami), ("package-other.json", other)):
        (folder / package).write_text(json.dumps({"urls": [[n, RELEASE + n] for n in names]}))
    cross = _fake_mpy_cross(tmp_path)
    if port_size:
        cross.write_text(
            cross.read_text() + "if args[-1].endswith('jacdac_port_other.py'):\n"
            f"    open(args[args.index('-o') + 1], 'ab').write(bytes({port_size}))\n"
        )
    out = tmp_path / "out"
    argv = ["--mpy-cross", str(cross), "--lib", str(folder.parent), "--out", str(out)]
    return argv, out, steami


def test_a_second_port_is_built_and_left_out_of_the_steami_zip_mock(tmp_path):
    argv, out, steami = _library_with_two_ports(tmp_path, 0)
    assert build.main(argv) == 0
    assert (out / "jacdac_port_other.mpy").exists()
    with zipfile.ZipFile(out / "jacdac-mpy-dev.zip") as zipped:
        assert sorted(zipped.namelist()) == sorted(steami)


def test_the_base_budget_is_for_each_package_mock(tmp_path, capsys):
    argv, _, _ = _library_with_two_ports(tmp_path, 10500)
    assert build.main(argv) == 1
    errors = [e for e in capsys.readouterr().out.splitlines() if e.startswith("::error::")]
    assert len(errors) == 1
    assert "jacdac_port_other.mpy" in errors[0] and "stm32wb" not in errors[0]
