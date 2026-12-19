"""Mock tests of scripts/extract_api.py, the public API file of each release.

The online editor downloads steami-api-<version>.json to complete and explain
what a program types: a name missing or invented here is a function the editor
suggests and the board does not have. The tests run on the real library
sources and on the stubs installed by the `dev` extra (the CI installs them).
"""

import ast
import importlib.metadata
import importlib.util
import json
import re
from pathlib import Path

import pytest
import tomllib
import yaml

ROOT = Path(__file__).parent.parent
LIB = ROOT / "lib"
WORKFLOWS = ROOT / ".github" / "workflows"

_spec = importlib.util.spec_from_file_location("extract_api", ROOT / "scripts" / "extract_api.py")
extract_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extract_api)


@pytest.fixture(scope="module")
def api():
    # No skip: without the stubs (pip install -e ".[dev]") this fails, loudly.
    return extract_api.extraire(LIB, extract_api.stubs_dir(), "v9.9.9")


def _names(api):
    """Every name of the description: modules, classes, functions, members.

    Parameters are left out: bq27441's block_data_class(self, _id) really is
    called that, and a keyword call needs the true name.
    """
    for module, info in api["modules"].items():
        yield module
        yield from info["constantes"]
        yield from info["fonctions"]
        for cls, content in info["classes"].items():
            yield cls
            yield from content["constantes"]
            yield from content["proprietes"]
            yield from content["methodes"]
        for name, content in info["instances"].items():
            yield name
            yield from content["constantes"]
            yield from content["proprietes"]
            yield from content["methodes"]


def _submodules():
    tree = ast.parse((LIB / "steami" / "steami" / "__init__.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "_SUBMODULES":
            return ast.literal_eval(node.value)
    raise AssertionError("no _SUBMODULES in steami/__init__.py")


def test_every_key_is_always_present_mock(api):
    for info in api["modules"].values():
        assert set(info) == {"source", "classes", "fonctions", "constantes", "instances"}
        for content in info["classes"].values():
            assert set(content) == {"init", "methodes", "proprietes", "constantes"}
        for content in info["instances"].values():
            assert set(content) == {"methodes", "proprietes", "constantes"}


def test_document_header_mock(api):
    assert api["format"] == 1
    assert api["version"] == "v9.9.9"
    assert set(api) == {"format", "version", "modules"}


def test_distance_has_its_own_and_the_handle_methods_mock(api):
    distance = api["modules"]["steami"]["classes"]["Distance"]
    assert distance["init"] == []
    for method in ("read", "cm", "begin", "is_available", "status", "error", "chip"):
        assert method in distance["methodes"], method
    assert distance["methodes"]["read"] == []


def test_screen_text_signature_mock(api):
    screen = api["modules"]["steami"]["classes"]["Screen"]
    assert screen["methodes"]["text"] == [
        ["text", None],
        ["at", "'CENTER'"],
        ["color", "WHITE"],
        ["scale", "1"],
    ]
    # inherited from the drawing class and from Handle, flattened
    assert "begin" in screen["methodes"] and "circle" in screen["methodes"]


def test_class_constants_and_properties_are_apart_mock(api):
    classes = api["modules"]["steami"]["classes"]
    assert classes["Led"]["constantes"] == ["BLUE", "GREEN", "RED"]
    assert classes["Led"]["proprietes"] == []
    assert "on" in classes["Led"]["methodes"]
    screen = api["modules"]["steami_screen"]["classes"]["Screen"]
    assert screen["constantes"] == ["CHAR_H", "CHAR_W"]
    assert screen["proprietes"] == ["center", "height", "k", "max_chars", "radius", "width"]
    assert not {"center", "width"} & set(screen["methodes"])
    # the function classes of steami expose no attribute: Screen only inherits its two
    for name, cls in classes.items():
        if name != "Screen":
            assert cls["proprietes"] == [] or name == "Vector", name
    assert classes["Screen"]["proprietes"] == screen["proprietes"]
    assert classes["Vector"]["proprietes"] == ["x", "y", "z"]


def test_the_shared_instance_is_an_instance_not_a_class_mock(api):
    steami = api["modules"]["steami"]
    assert "Steami" not in steami["classes"]
    board = steami["instances"]["Steami"]
    assert {"begin", "has", "release", "i2c"} <= set(board["methodes"])
    assert set(steami["instances"]) == {"Steami"}
    assert all(not m["instances"] for n, m in api["modules"].items() if n != "steami")


def test_static_and_class_methods_drop_no_real_parameter_mock(api):
    slider = api["modules"]["jacdac_slider"]["classes"]["Slider"]
    assert slider["methodes"]["choose"] == [["text", None], ["timeout_ms", "None"]]


def test_no_private_name_mock(api):
    private = [name for name in _names(api) if name.startswith("_")]
    assert private == []


def test_functions_and_constants_of_the_lazy_table_mock(api):
    steami = api["modules"]["steami"]
    assert steami["fonctions"]["tone"][0] == ["frequency", None]
    assert steami["fonctions"]["tone"][1][0] == "duration_ms"
    assert "PAD_P24" in steami["constantes"]
    assert "Vector" in steami["classes"]


def test_every_submodules_name_is_in_the_result_mock(api):
    steami = api["modules"]["steami"]
    present = (
        set(steami["classes"])
        | set(steami["fonctions"])
        | set(steami["constantes"])
        | set(steami["instances"])
    )
    assert set(_submodules()) == present


def test_modules_are_named_as_imported_mock(api):
    modules = api["modules"]
    for name in (
        "steami",
        "steami_screen",
        "wsen_hids",
        "wsen_pads",
        "daplink_bridge",
        "daplink_flash",
        "steami_config",
        "jacdac",
        "jacdac_rgbring",
        "bme280",
    ):
        assert modules[name]["source"] == "lib", name
    assert not [name for name in modules if "-" in name]
    assert "WSEN_HIDS" in modules["wsen_hids"]["classes"]
    assert modules["jacdac"]["classes"]["RgbRing"]["methodes"]


def test_packages_expose_what_they_export_mock(api):
    screen = api["modules"]["steami_screen"]
    assert {"Screen", "GC9A01Display", "SSD1327Display"} <= set(screen["classes"])
    assert "rgb_to_rgb565" in screen["fonctions"] and "WHITE" in screen["constantes"]
    # helpers of the device module that __all__ does not export stay out
    assert "rgb_to_gray4" in screen["fonctions"] and "_int_text" not in screen["fonctions"]
    # only in a firmware built with IM34DT05_DIAG: not in the release firmware
    assert "compute_dominant_frequency" not in api["modules"]["im34dt05"]["fonctions"]


def test_stub_modules_are_the_closed_list_mock(api):
    stubs = {name for name, info in api["modules"].items() if info["source"] == "stubs"}
    assert stubs == {"time", "random", "math", "machine", "struct", "gc", "sys"}
    assert api["modules"]["time"]["fonctions"]["sleep_ms"] == [["ms", None]]
    assert "randint" in api["modules"]["random"]["fonctions"]
    assert "collect" in api["modules"]["gc"]["fonctions"]
    assert "sqrt" in api["modules"]["math"]["fonctions"]


def test_every_listed_stub_name_is_in_the_result_and_nothing_else_mock(api):
    for name, wanted in extract_api.STUB_API.items():
        module = api["modules"][name]
        assert sorted(module["fonctions"]) == sorted(wanted.get("fonctions", ()))
        assert module["constantes"] == sorted(wanted.get("constantes", ()))
        assert sorted(module["classes"]) == sorted(wanted.get("classes", ()))
        for cls, members in wanted.get("classes", {}).items():
            content = module["classes"][cls]
            shown = [*content["methodes"], *content["proprietes"], *content["constantes"]]
            assert sorted(shown) == sorted(members), cls


def test_names_the_firmware_does_not_have_are_left_out_mock(api):
    # MICROPY_PY_SYS_ATEXIT is 0 and TRACEBACKLIMIT needs the EVERYTHING ROM level
    sys_module = api["modules"]["sys"]
    assert "atexit" not in sys_module["fonctions"]
    assert "tracebacklimit" not in sys_module["constantes"]
    assert {"argv", "path", "stdout", "version_info"} <= set(sys_module["constantes"])
    assert set(sys_module["fonctions"]) == {"exit", "print_exception"}
    assert set(api["modules"]["struct"]["fonctions"]) == {
        "calcsize",
        "pack",
        "pack_into",
        "unpack",
        "unpack_from",
    }
    classes = api["modules"]["machine"]["classes"]
    # stubs generated on a STM32F405 board
    assert not {"drive", "DRIVE_0", "PULL_HOLD", "AF9_CAN1"} & {
        *classes["Pin"]["methodes"],
        *classes["Pin"]["constantes"],
    }
    assert not {"read", "width", "atten"} & set(classes["ADC"]["methodes"])
    assert not {"alarm", "memory"} & set(classes["RTC"]["methodes"])
    assert not {"IRQ_BREAK", "INV_TX"} & set(classes["UART"]["constantes"])


def test_machine_has_its_classes_functions_and_constants_mock(api):
    machine = api["modules"]["machine"]
    assert set(machine["classes"]) == {"Pin", "ADC", "I2C", "SPI", "UART", "Timer", "RTC"}
    assert {"reset", "reset_cause", "freq", "unique_id", "lightsleep", "deepsleep", "idle"} <= set(
        machine["fonctions"]
    )
    assert {"disable_irq", "enable_irq", "time_pulse_us"} <= set(machine["fonctions"])
    assert "HARD_RESET" in machine["constantes"] and "PWRON_RESET" in machine["constantes"]
    pin = machine["classes"]["Pin"]
    assert {"IN", "OUT", "PULL_UP", "AF4_I2C1"} <= set(pin["constantes"])
    assert {"value", "on", "off", "irq"} <= set(pin["methodes"])
    assert machine["classes"]["SPI"]["constantes"] == ["LSB", "MSB"]


def test_overloads_give_the_most_complete_signature_mock(api):
    i2c = api["modules"]["machine"]["classes"]["I2C"]
    assert [name for name, _ in i2c["init"]] == ["id", "scl", "sda", "freq", "timeout"]
    pin = api["modules"]["machine"]["classes"]["Pin"]
    assert pin["methodes"]["value"] == [["x", None]]


def test_no_positional_marker_and_star_names_keep_their_star_mock(api):
    for info in api["modules"].values():
        everything = list(info["fonctions"].values())
        for content in info["classes"].values():
            everything += [content["init"], *content["methodes"].values()]
        for params in everything:
            assert all(name not in ("/", "*", "**") for name, _ in params)
    assert ["*v", None] in api["modules"]["struct"]["fonctions"]["pack"]


def test_an_unknown_stub_default_is_the_text_three_dots_mock(api):
    assert ["sample_ns", "..."] in api["modules"]["machine"]["classes"]["ADC"]["init"]
    assert 'default that is\nthe text "..." is an UNKNOWN default' in extract_api.__doc__


def test_unparsed_text_of_defaults_mock(api):
    assert api["modules"]["steami"]["fonctions"]["tone"] == [
        ["frequency", None],
        ["duration_ms", "0"],
    ]
    assert ["at", "'CENTER'"] in api["modules"]["steami_screen"]["classes"]["Screen"]["methodes"][
        "text"
    ]


def test_result_is_deterministic_mock(api):
    again = extract_api.extraire(LIB, extract_api.stubs_dir(), "v9.9.9")
    assert extract_api.serialiser(api) == extract_api.serialiser(again)
    text = extract_api.serialiser(api)
    assert json.loads(text) == api
    assert text.endswith("\n")


def test_main_writes_the_file_mock(tmp_path):
    out = tmp_path / "api" / "steami-api-v1.2.3.json"
    extract_api.main(["--lib", str(LIB), "--version", "v1.2.3", "--out", str(out)])
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["version"] == "v1.2.3" and "steami" in data["modules"]


def test_a_name_that_cannot_be_found_fails_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "demo" / "demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('__all__ = ["Missing"]\n', encoding="utf-8")
    with pytest.raises(extract_api.ExtractError, match="Missing"):
        extract_api.extraire(lib, extract_api.stubs_dir(), "dev")


def test_extraction_of_a_small_library_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "demo-chip" / "demo_chip"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "from .device import Base, Chip, helper, LIMIT\n__all__ = ['Chip', 'helper', 'LIMIT']\n",
        encoding="utf-8",
    )
    (package / "device.py").write_text(
        "LIMIT = 3\n\n\n"
        "def helper(a, b=2, *rest, key=None, **extra):\n    pass\n\n\n"
        "class Base:\n    KIND = 'x'\n\n    def __init__(self, bus):\n        pass\n\n"
        "    def ping(self):\n        pass\n\n    def _hidden(self):\n        pass\n\n\n"
        "class Chip(Base):\n    @property\n    def size(self):\n        return 1\n\n"
        "    @size.setter\n    def size(self, value):\n        pass\n\n"
        "    def ping(self, loud=True):\n        pass\n",
        encoding="utf-8",
    )
    result = extract_api.extraire(lib, extract_api.stubs_dir(), "dev")["modules"]["demo_chip"]
    assert result["constantes"] == ["LIMIT"]
    assert result["fonctions"] == {
        "helper": [["a", None], ["b", "2"], ["*rest", None], ["key", "None"], ["**extra", None]]
    }
    chip = result["classes"]["Chip"]
    assert chip == {
        "init": [["bus", None]],
        "methodes": {"ping": [["loud", "True"]]},
        "proprietes": ["size"],
        "constantes": ["KIND"],
    }
    assert result["instances"] == {}


def test_an_object_made_at_import_time_is_an_instance_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "demo" / "demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("from demo.board import Board\n__all__ = ['Board']\n")
    (package / "board.py").write_text(
        "class _Board:\n    RATE = 1\n\n    def begin(self, release=None):\n        pass\n\n"
        "    @property\n    def name(self):\n        return 'x'\n\n\nBoard = _Board()\n",
        encoding="utf-8",
    )
    result = extract_api.extraire(lib, extract_api.stubs_dir(), "dev")["modules"]["demo"]
    assert result["classes"] == {}
    assert result["instances"] == {
        "Board": {
            "methodes": {"begin": [["release", "None"]]},
            "proprietes": ["name"],
            "constantes": ["RATE"],
        }
    }


def test_stubs_are_pinned_to_the_version_installed_mock():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pinned = {}
    for requirement in project["project"]["optional-dependencies"]["api"]:
        name, version = re.fullmatch(r"([\w.-]+)==(\S+)", requirement).groups()
        pinned[name] = version
    assert set(pinned) == {"micropython-stm32-stubs", "micropython-stdlib-stubs"}
    for name, version in pinned.items():
        assert importlib.metadata.version(name) == version
    # the stubs of MicroPython v1.29.0 are the ones of the firmware
    assert pinned["micropython-stm32-stubs"].startswith(extract_api.MICROPYTHON + ".")


def test_dev_extra_includes_the_api_extra_mock():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    dev = project["project"]["optional-dependencies"]["dev"]
    assert "micropython-steami-lib[api]" in dev


def test_release_attaches_the_api_file_mock():
    data = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    steps = data["jobs"]["micropython-firmware"]["steps"]

    def index(text):
        return next(i for i, step in enumerate(steps) if text in str(step.get("run", "")))

    install = index('pip install ".[api]"')
    api = index("make api")
    attach = index("gh release upload")
    assert install <= api < attach
    assert 'VERSION="v${{ needs.release.outputs.new-release-version }}"' in steps[api]["run"]
    run = steps[attach]["run"]
    sums = run.split("sha256sum", 1)[1].split("> SHA256SUMS")[0]
    assert "steami-api-${VERSION}.json" in sums
    assert run.index("steami-api-${VERSION}.json") < run.index("> SHA256SUMS")
    assert "steami-api-${VERSION}.json" in run.split("gh release upload", 1)[1]
