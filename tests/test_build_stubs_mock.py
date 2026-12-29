"""Tests of scripts/build_stubs.py, the typing stubs for VS Code (Pylance) and pyright.

A name missing from a stub is underlined in a program that works on the board.
The stubs are built once from the real sources, then compared with the public API
of the online editor (scripts/extract_api.py).
"""

import ast
import builtins
import importlib.util
import sys
from pathlib import Path

import pytest

pytest.importorskip("mypy", reason="stubgen is in the dev extra")

ROOT = Path(__file__).parent.parent


# Types that only the viper compiler knows, in the internal functions of jacdac_native.
VIPER_TYPES = {"ptr8", "ptr32"}


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build_stubs = _load("build_stubs")
extract_api = _load("extract_api")


@pytest.fixture(scope="module")
def stubs(tmp_path_factory):
    out = tmp_path_factory.mktemp("stubs") / "out"
    build_stubs.main(["--out", str(out), "--version", "v1.2.3"])
    return out


@pytest.fixture(scope="module")
def trees(stubs):
    """Module name -> the parsed stub."""
    found = {}
    for path in stubs.rglob("*.pyi"):
        parts = path.relative_to(stubs).with_suffix("").parts
        name = ".".join(part for part in parts if part != "__init__")
        found[name] = ast.parse(path.read_text(encoding="utf-8"))
    return found


def _class(trees, module, name):
    return next(n for n in trees[module].body if isinstance(n, ast.ClassDef) and n.name == name)


def test_every_public_name_is_in_the_stubs(trees):
    api = extract_api.extraire(ROOT / "lib", "v1.2.3")
    modules = {name: info for name, info in api["modules"].items() if info["source"] == "lib"}
    assert len(modules) > 40
    for module, info in modules.items():
        names = {*info["classes"], *info["fonctions"], *info["constantes"], *info["instances"]}
        assert not names - build_stubs._bound(trees[module]), module


def test_the_types_in_quotes_are_imported(trees):
    for module, tree in trees.items():
        if module == build_stubs.TYPES_MODULE:
            continue
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        for node in ast.walk(tree):  # what a class defines is used in its body
            if isinstance(node, ast.ClassDef):
                used -= build_stubs._bound(node)
        known = build_stubs._bound(tree) | set(dir(builtins)) | VIPER_TYPES
        assert not used - known, module


def test_a_class_keeps_its_signatures_and_docstrings(trees):
    distance = _class(trees, "steami.distance", "Distance")
    assert ast.get_docstring(distance)
    read = next(n for n in distance.body if getattr(n, "name", "") == "read")
    assert ast.unparse(read.returns) == "int"
    assert "millimetres" in ast.get_docstring(read)


def test_a_constant_keeps_its_value(trees):
    led = ast.unparse(_class(trees, "steami.led", "Led"))
    assert "RED: Final = 'RED'" in led
    # AVG_2 = AVG_2 in the class, a const() of another module.
    assert "AVG_2: Final = 0" in ast.unparse(_class(trees, "wsen_hids.device", "WSEN_HIDS"))


def test_an_object_of_a_module_has_its_class(trees):
    board = trees["steami.board"]
    steami = next(n for n in board.body if build_stubs._name(n) == "Steami")
    assert ast.unparse(steami) == "Steami: _Board"


def test_an_unknown_name_is_not_accepted(trees):
    for module in ("steami", "jacdac"):
        assert "__getattr__" not in {getattr(node, "name", None) for node in trees[module].body}


def _parameters(tree, name):
    """The parameters of each version of a method of BLE, without self."""
    ble = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "BLE")
    methods = [n for n in ble.body if getattr(n, "name", "") == name]
    return [[a.arg for a in m.args.posonlyargs + m.args.args][1:] for m in methods]


def test_bluetooth_has_the_parameters_of_the_firmware(trees):
    # extmod/modbluetooth.c; the stubs of micropython-stubs have mistakes here.
    tree = trees["bluetooth"]
    assert _parameters(tree, "gatts_notify") == [["conn_handle", "value_handle", "data"]]
    assert _parameters(tree, "gatts_indicate") == [["conn_handle", "value_handle", "data"]]
    assert _parameters(tree, "gatts_set_buffer") == [["value_handle", "len", "append"]]
    assert _parameters(tree, "gap_pair") == [["conn_handle"]]
    assert "handle: memoryview" not in ast.unparse(tree)


def test_aioble_is_in_the_package_with_its_license(stubs, trees):
    exported = build_stubs._bound(trees["aioble"])
    assert {"scan", "advertise", "Device", "Service", "Characteristic"} <= exported
    assert "Jos Verlinde" in (stubs / "LICENSE-micropython-stubs.md").read_text(encoding="utf-8")


def test_the_package_has_the_version_without_the_v(stubs):
    text = (stubs / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "1.2.3"' in text
    assert 'name = "micropython-steami-stubs"' in text


@pytest.fixture(autouse=True)
def _path(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
