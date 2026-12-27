"""Mock tests of scripts/extract_api.py, the public API file of each release.

The online editor downloads steami-api-<version>.json to complete and explain
what a program types: a name missing or invented here is a function the editor
suggests and the board does not have. The tests run on the real library
sources and on the table of MicroPython names written by hand in
scripts/micropython_api.py (nothing to install: the standard library is enough).
"""

import ast
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parent.parent
LIB = ROOT / "lib"
WORKFLOWS = ROOT / ".github" / "workflows"

_spec = importlib.util.spec_from_file_location("extract_api", ROOT / "scripts" / "extract_api.py")
extract_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extract_api)


@pytest.fixture(scope="module")
def api():
    return extract_api.extraire(LIB, "v9.9.9")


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
        assert set(info) - {"types", "noms"} == {
            "source",
            "classes",
            "fonctions",
            "constantes",
            "instances",
        }
        for content in info["classes"].values():
            assert set(content) - {"types"} == {"init", "methodes", "proprietes", "constantes"}
        for content in info["instances"].values():
            assert set(content) - {"types"} == {"methodes", "proprietes", "constantes"}


def test_document_header_mock(api):
    assert api["format"] == 1
    assert api["version"] == "v9.9.9"
    assert set(api) == {"format", "version", "modules", "python", "sous_modules", "types"}


def test_distance_has_its_own_and_the_handle_methods_mock(api):
    distance = api["modules"]["steami"]["classes"]["Distance"]
    assert distance["init"] == []
    for method in ("read", "cm", "set_fast", "begin", "is_available", "status", "error", "chip"):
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


def test_jacdac_gives_the_class_of_each_module_file_mock(api):
    jacdac = api["modules"]["jacdac"]
    package = json.loads((LIB / "jacdac" / "package.json").read_text(encoding="utf-8"))
    files = {place.removesuffix(".mpy") for place, _ in package["urls"]}
    internal = {"byteport", "choose", "native", "port_stm32wb", "sensor"}
    expected = files - {"jacdac"} - {f"jacdac_{name}" for name in internal}
    own = ast.parse((LIB / "jacdac" / "jacdac.py").read_text(encoding="utf-8")).body
    names = {*jacdac["classes"], *jacdac["fonctions"]} - {getattr(n, "name", "") for n in own}
    assert {f"jacdac_{name.lower()}" for name in names} == expected


def test_packages_expose_what_they_export_mock(api):
    screen = api["modules"]["steami_screen"]
    assert {"Screen", "GC9A01Display", "SSD1327Display"} <= set(screen["classes"])
    assert "rgb_to_rgb565" in screen["fonctions"] and "WHITE" in screen["constantes"]
    # helpers of the device module that __all__ does not export stay out
    assert "rgb_to_gray4" in screen["fonctions"] and "_int_text" not in screen["fonctions"]
    # only in a firmware built with IM34DT05_DIAG: not in the release firmware
    assert "compute_dominant_frequency" not in api["modules"]["im34dt05"]["fonctions"]


def test_const_submodules_are_apart_mock(api):
    found = api["sous_modules"]
    assert {"FILTER_16", "OSRS_X2", "STANDBY_1000_MS"} <= set(found["bme280.const"]["constantes"])
    assert "ODR_10_HZ" in found["wsen_pads.const"]["constantes"]
    assert {"MCP23009_BTN_UP", "MCP23009_I2C_ADDR"} <= set(found["mcp23009e.const"]["constantes"])
    assert "DAPLINK_BRIDGE_WHO_AM_I_VAL" in found["daplink_bridge.const"]["constantes"]
    for name, info in found.items():
        package, last = name.split(".")
        assert last == "const" and package in api["modules"], name
        assert set(info) - {"types", "choix"} == set(api["modules"][package]) - {"types"}, name
        assert not [n for n in info["constantes"] if n.startswith("_") or n == "const"], name
    # a reader of the first format asks "modules" for what a program can import
    assert not [name for name in api["modules"] if "." in name]


def test_the_choices_are_what_the_types_name_in_their_order_mock(api):
    found = api["sous_modules"]
    choices = found["bme280.const"]["choix"]
    filters = ["FILTER_OFF", "FILTER_2", "FILTER_4", "FILTER_8", "FILTER_16"]
    assert [n for n in choices if n.startswith("FILTER")] == filters
    assert not {"BME280_CHIP_ID", "REG_CONFIG", "FILTER_SHIFT"} & set(choices)
    # named through the class: WSEN_HIDS.AVG_2 = AVG_2
    assert {"AVG_2", "ODR_7_HZ"} <= set(found["wsen_hids.const"]["choix"])
    assert "choix" not in found["daplink_bridge.const"]
    for name, info in found.items():
        chosen = info.get("choix", [])
        assert len(chosen) == len(set(chosen)), name
        assert set(chosen) <= set(info["constantes"]), name


def test_the_const_of_a_package_with_a_lazy_table_is_internal_mock(api):
    assert "steami.const" not in api["sous_modules"]


def test_only_const_submodules_with_a_public_name_are_described_mock(tmp_path):
    for chip, constants in (("one", "REG_ID = const(1)\n_B = 2\n"), ("two", "_B = 2\n")):
        package = tmp_path / "lib" / chip / chip
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("from .device import Chip\n", encoding="utf-8")
        (package / "device.py").write_text("class Chip:\n    pass\n", encoding="utf-8")
        text = "from micropython import const\n\n" + constants
        (package / "const.py").write_text(text, encoding="utf-8")
    found = extract_api.extraire(tmp_path / "lib", "dev")["sous_modules"]
    assert list(found) == ["one.const"]
    assert found["one.const"]["constantes"] == ["REG_ID"]


def test_micropython_modules_are_the_closed_list_mock(api):
    table = {name for name, info in api["modules"].items() if info["source"] == "micropython"}
    assert table == {"time", "random", "math", "machine", "struct", "gc", "sys"}
    assert not [n for n, i in api["modules"].items() if i["source"] not in ("lib", "micropython")]
    assert api["modules"]["time"]["fonctions"]["sleep_ms"] == [["ms", None]]
    assert "randint" in api["modules"]["random"]["fonctions"]
    assert "collect" in api["modules"]["gc"]["fonctions"]
    assert "sqrt" in api["modules"]["math"]["fonctions"]
    assert extract_api._table().VERSION == "v1.29.0"


def test_names_the_firmware_does_not_have_are_left_out_mock(api):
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
    assert not {"drive", "DRIVE_0", "PULL_HOLD", "AF9_CAN1"} & {
        *classes["Pin"]["methodes"],
        *classes["Pin"]["constantes"],
    }
    assert not {"read", "width", "atten"} & set(classes["ADC"]["methodes"])
    assert not {"alarm", "memory"} & set(classes["RTC"]["methodes"])
    assert not {"IRQ_BREAK", "INV_TX"} & set(classes["UART"]["constantes"])


def test_the_names_of_python_mock(api):
    assert api["python"] == sorted(api["python"])
    assert {"print", "OSError", "ZeroDivisionError"} <= set(api["python"])
    assert not {"FileNotFoundError", "vars", "machine"} & set(api["python"])


def test_complete_modules_have_all_their_names_mock(api):
    complete = {name: m["noms"] for name, m in api["modules"].items() if "noms" in m}
    assert set(complete) == {"machine", "math", "random", "time"}
    # Those without a signature are only there.
    assert {"bootloader", "mem32"} <= set(complete["machine"])
    assert "mem32" not in api["modules"]["machine"]["constantes"]
    assert {"sleep_ms", "strftime"} <= set(complete["time"])
    assert "monotonic" not in complete["time"]
    for names in complete.values():
        assert names == sorted(names)
        assert not [n for n in names if n.startswith("_")]


def _described(module):
    return {*module["classes"], *module["fonctions"], *module["constantes"]}


def test_a_described_name_is_in_the_firmware_mock(api):
    for module in api["modules"].values():
        if "noms" in module:
            assert _described(module) <= set(module["noms"])


@pytest.mark.parametrize("module", ["time", "gc"])
def test_a_described_name_that_the_firmware_lacks_fails_mock(module):
    names = extract_api._firmware_names()
    names["modules"][module] = ["other"]
    with pytest.raises(extract_api.ExtractError, match=rf"{module}\.\w+"):
        extract_api.check_names(extract_api.extraire(LIB, "dev")["modules"], names)


def test_a_module_that_the_firmware_lacks_fails_mock(api):
    names = extract_api._firmware_names()
    del names["modules"]["math"]
    with pytest.raises(extract_api.ExtractError, match="math"):
        extract_api.check_names(api["modules"], names)


def _machine(api):
    return api["modules"]["machine"]


def test_machine_has_its_classes_functions_and_constants_mock(api):
    machine = _machine(api)
    assert {"Pin", "ADC", "I2C", "SPI", "UART", "Timer", "RTC"} <= set(machine["classes"])
    assert {"reset", "reset_cause", "freq", "unique_id", "lightsleep", "deepsleep", "idle"} <= set(
        machine["fonctions"]
    )
    assert {"disable_irq", "enable_irq", "time_pulse_us"} <= set(machine["fonctions"])
    assert "HARD_RESET" in machine["constantes"] and "PWRON_RESET" in machine["constantes"]
    pin = machine["classes"]["Pin"]
    assert {"IN", "OUT", "PULL_UP", "AF4_I2C1"} <= set(pin["constantes"])
    assert {"value", "on", "off", "irq"} <= set(pin["methodes"])
    assert machine["classes"]["SPI"]["constantes"] == ["LSB", "MSB"]


def test_i2c_and_spi_of_the_firmware_are_the_software_ones_mock(api):
    classes = _machine(api)["classes"]
    i2c = classes["I2C"]
    # the board has no hardware I2C bus: start, stop, readinto, write raise
    assert [p[0] for p in i2c["init"]] == ["id", "freq", "timeout"]
    assert not {"init", "start", "stop", "readinto", "write"} & set(i2c["methodes"])
    assert {"scan", "readfrom", "writeto", "readfrom_mem", "writeto_mem"} <= set(i2c["methodes"])
    assert "scl" not in str(i2c) and "sda" not in str(i2c)
    spi = classes["SPI"]
    assert "sck" not in str(spi) and "mosi" not in str(spi) and "miso" not in str(spi)
    assert [p[0] for p in spi["init"]][:2] == ["id", "baudrate"]


def test_signatures_checked_against_the_c_sources_mock(api):
    machine = _machine(api)
    classes = machine["classes"]
    functions = machine["fonctions"]
    assert [p[0] for p in functions["freq"]] == ["sysclk", "hclk", "pclk1", "pclk2"]
    assert all(p[1] == "..." for p in functions["freq"])
    assert functions["lightsleep"] == [["time_ms", "..."]]
    assert functions["deepsleep"] == [["time_ms", "..."]]
    pin = classes["Pin"]
    assert pin["methodes"]["value"] == [["value", "..."]]
    assert pin["methodes"]["mode"] == [] and pin["methodes"]["pull"] == []
    assert pin["init"][:2] == [["id", None], ["mode", "..."]]
    assert pin["methodes"]["init"][0] == ["mode", None]
    assert "drive" not in str(pin["init"]) and "drive" not in str(pin["methodes"]["init"])
    assert [p[0] for p in pin["methodes"]["irq"]] == ["handler", "trigger", "hard"]
    assert classes["RTC"]["init"] == [] and classes["RTC"]["methodes"]["init"] == []
    assert classes["RTC"]["methodes"]["datetime"] == [["datetimetuple", "..."]]
    assert classes["ADC"]["init"] == [["pin", None]]
    uart = classes["UART"]
    assert ["baudrate", None] in uart["methodes"]["init"]
    for name in ("tx", "rx", "txbuf", "rts", "cts"):
        assert name not in [p[0] for p in uart["init"] + uart["methodes"]["init"]]
    assert uart["methodes"]["read"] == [["nbytes", "..."]]
    assert uart["methodes"]["readinto"] == [["buf", None], ["nbytes", "..."]]
    assert classes["Timer"]["init"][0] == ["id", "-1"]
    assert {"freq", "tick_hz"} <= {p[0] for p in classes["Timer"]["init"]}
    random = api["modules"]["random"]["fonctions"]
    assert random["randrange"] == [["start", None], ["stop", "..."], ["step", "1"]]
    assert api["modules"]["math"]["fonctions"]["log"] == [["x", None], ["base", "..."]]
    assert api["modules"]["gc"]["fonctions"]["threshold"] == [["amount", "..."]]


def test_no_required_parameter_follows_an_optional_one_mock(api):
    assert extract_api.problems_of_signatures(api["modules"]) == []


def test_a_required_parameter_after_an_optional_one_is_reported_mock():
    modules = {
        "m": {
            "fonctions": {"f": [["a", "1"], ["b", None]]},
            "classes": {},
        }
    }
    assert "m.f: b" in extract_api.problems_of_signatures(modules)[0]


def test_no_positional_marker_and_star_names_keep_their_star(api):
    for info in api["modules"].values():
        everything = list(info["fonctions"].values())
        for content in info["classes"].values():
            everything += [content["init"], *content["methodes"].values()]
        for params in everything:
            assert all(param[0] not in ("/", "*", "**") for param in params)
            assert all(
                len(param) in (2, 3) and (len(param) == 2 or param[2] is True) for param in params
            )
    assert ["*v", None] in api["modules"]["struct"]["fonctions"]["pack"]


def test_an_unknown_default_is_the_text_three_dots_mock(api):
    assert ["secs", "..."] in [api["modules"]["time"]["fonctions"]["localtime"][0]]
    assert 'the text "..." is an UNKNOWN default' in " ".join(extract_api.__doc__.split())


def test_unparsed_text_of_defaults_mock(api):
    assert api["modules"]["steami"]["fonctions"]["tone"] == [
        ["frequency", None],
        ["duration_ms", "0"],
    ]
    assert ["at", "'CENTER'"] in api["modules"]["steami_screen"]["classes"]["Screen"]["methodes"][
        "text"
    ]


def test_result_is_deterministic_mock(api):
    again = extract_api.extraire(LIB, "v9.9.9")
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
        extract_api.extraire(lib, "dev")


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
    result = extract_api.extraire(lib, "dev")["modules"]["demo_chip"]
    assert result["constantes"] == ["LIMIT"]
    assert result["fonctions"] == {
        "helper": [
            ["a", None],
            ["b", "2"],
            ["*rest", None],
            ["key", "None", True],
            ["**extra", None],
        ]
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
    result = extract_api.extraire(lib, "dev")["modules"]["demo"]
    assert result["classes"] == {}
    assert result["instances"] == {
        "Board": {
            "methodes": {"begin": [["release", "None"]]},
            "proprietes": ["name"],
            "constantes": ["RATE"],
        }
    }


def test_release_attaches_the_api_file_mock():
    data = yaml.safe_load((WORKFLOWS / "release.yml").read_text(encoding="utf-8"))
    steps = data["jobs"]["micropython-firmware"]["steps"]

    def index(text):
        return next(i for i, step in enumerate(steps) if text in str(step.get("run", "")))

    api = index("make api")
    attach = index("gh release upload")
    assert api < attach
    assert not [s for s in steps if "pip install" in str(s.get("run", "")) and "api" in str(s)]
    assert 'VERSION="v${{ needs.release.outputs.new-release-version }}"' in steps[api]["run"]
    run = steps[attach]["run"]
    sums = run.split("sha256sum", 1)[1].split("> SHA256SUMS")[0]
    assert "steami-api-${VERSION}.json" in sums
    assert run.index("steami-api-${VERSION}.json") < run.index("> SHA256SUMS")
    assert "steami-api-${VERSION}.json" in run.split("gh release upload", 1)[1]


def test_the_pull_request_workflow_builds_the_api_and_checks_the_version_mock():
    data = yaml.safe_load((WORKFLOWS / "firmware.yml").read_text(encoding="utf-8"))
    steps = next(job["steps"] for job in data["jobs"].values() if "steps" in job)
    runs = [str(step.get("run", "")) for step in steps]
    library = next(i for i, run in enumerate(runs) if "make library-mpy" in run)
    api = next(i for i, run in enumerate(runs) if "make api" in run)
    check = next(
        i for i, run in enumerate(runs) if "--check-fork .build/micropython-steami" in run
    )
    assert library < api < check
    assert steps[api]["if"] == steps[check]["if"] == "steps.decide.outputs.build == 'true'"
    release = (WORKFLOWS / "release.yml").read_text(encoding="utf-8")
    assert "--check-fork" not in release


def test_pyproject_has_no_api_extra_mock():
    assert "api" not in (ROOT / "pyproject.toml").read_text(encoding="utf-8").split("[tool.")[0]


def _fork(tmp_path, major, minor, micro):
    (tmp_path / "py").mkdir()
    (tmp_path / "py" / "mpconfig.h").write_text(
        f"#define MICROPY_VERSION_MAJOR {major}\n#define MICROPY_VERSION_MINOR {minor}\n"
        f"#define MICROPY_VERSION_MICRO {micro}\n",
        encoding="utf-8",
    )
    return tmp_path


def test_check_fork_accepts_the_version_of_the_table_mock(tmp_path):
    assert extract_api.fork_version(_fork(tmp_path, 1, 29, 0)) == "v1.29.0"
    extract_api.check_fork(tmp_path)


def test_check_fork_fails_clearly_on_another_version_mock(tmp_path):
    with pytest.raises(extract_api.ExtractError, match=r"v1\.30\.0.*v1\.29\.0"):
        extract_api.check_fork(_fork(tmp_path, 1, 30, 0))


def test_check_fork_fails_without_version_mock(tmp_path):
    (tmp_path / "py").mkdir()
    (tmp_path / "py" / "mpconfig.h").write_text("nothing\n", encoding="utf-8")
    with pytest.raises(extract_api.ExtractError, match="MICROPY_VERSION"):
        extract_api.check_fork(tmp_path)


def test_a_module_without_public_name_fails_naming_it_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "empty-chip" / "empty_chip"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text('"""Nothing exported."""\n', encoding="utf-8")
    with pytest.raises(extract_api.ExtractError, match="empty_chip"):
        extract_api.extraire(lib, "dev")


def test_init_without_all_re_exports_what_it_imports_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "demo" / "demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(
        "from .device import Chip, helper as tool\nimport os\n", encoding="utf-8"
    )
    (package / "device.py").write_text(
        "class Chip:\n    def go(self):\n        pass\n\n\ndef helper(x):\n    pass\n",
        encoding="utf-8",
    )
    result = extract_api.extraire(lib, "dev")["modules"]["demo"]
    assert set(result["classes"]) == {"Chip"}
    assert result["fonctions"] == {"tool": [["x", None]]}


def test_a_method_alias_is_a_method_with_the_same_parameters_mock(tmp_path):
    lib = tmp_path / "lib"
    package = lib / "demo" / "demo"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("from .device import Chip\n", encoding="utf-8")
    (package / "device.py").write_text(
        "class Chip:\n    LIMIT = 3\n    OTHER = LIMIT\n\n"
        "    def rising(self, pin, debounce=5):\n        pass\n\n"
        "    raising = rising\n",
        encoding="utf-8",
    )
    chip = extract_api.extraire(lib, "dev")["modules"]["demo"]["classes"]["Chip"]
    assert (
        chip["methodes"]["raising"]
        == chip["methodes"]["rising"]
        == [["pin", None], ["debounce", "5"]]
    )
    assert chip["constantes"] == ["LIMIT", "OTHER"]


def test_the_mcp23009e_alias_is_a_method_mock(api):
    chip = api["modules"]["mcp23009e"]["classes"]["MCP23009E"]
    assert chip["methodes"]["interrupt_on_raising"] == chip["methodes"]["interrupt_on_rising"]
    assert "interrupt_on_raising" not in chip["constantes"]


def _by_name(params):
    return {p[0]: p for p in params}


def test_keyword_only_parameters_have_a_third_item_mock(api):
    machine = api["modules"]["machine"]["classes"]
    # Timer(-1, Timer.PERIODIC) and I2C(1, 400000) raise on the board
    timer = machine["Timer"]
    assert timer["init"][0] == ["id", "-1"]
    assert all(p[2] is True for p in timer["init"][1:]) and len(timer["init"][0]) == 2
    assert _by_name(machine["I2C"]["init"])["freq"] == ["freq", "400000", True]
    assert machine["I2C"]["init"][0] == ["id", None]
    assert _by_name(machine["SPI"]["init"])["baudrate"] == ["baudrate", "500000"]
    assert _by_name(machine["SPI"]["init"])["polarity"] == ["polarity", "0", True]
    assert all(len(p) == 3 for p in machine["SPI"]["methodes"]["init"])
    assert _by_name(machine["Pin"]["init"])["value"][2] is True
    assert len(_by_name(machine["Pin"]["init"])["af"]) == 2
    assert _by_name(machine["UART"]["init"])["stop"] == ["stop", "1"]
    assert _by_name(machine["UART"]["init"])["flow"] == ["flow", "0", True]
    assert _by_name(machine["I2C"]["methodes"]["readfrom_mem"])["addrsize"][2] is True


def test_keyword_only_parameters_of_the_library_are_marked(api):
    subtitle = api["modules"]["steami_screen"]["classes"]["Screen"]["methodes"]["subtitle"]
    assert subtitle == [["*lines", None], ["color", "DARK", True]]


def test_a_required_keyword_only_parameter_after_an_optional_one_is_legal_mock():
    assert extract_api.signature("baudrate=1, *, sck, mosi") == [
        ["baudrate", "1"],
        ["sck", None, True],
        ["mosi", None, True],
    ]
    modules = {
        "m": {
            "fonctions": {"f": [["a", "1"], ["b", None, True]]},
            "classes": {},
        }
    }
    assert extract_api.problems_of_signatures(modules) == []


def test_new_machine_classes_and_functions_mock(api):
    machine = api["modules"]["machine"]
    assert set(machine["classes"]) == {
        "Pin", "ADC", "I2C", "SPI", "UART", "Timer", "RTC",
        "PWM", "SoftI2C", "SoftSPI", "WDT", "Signal",
    }  # fmt: skip
    assert machine["fonctions"]["soft_reset"] == []
    pwm = machine["classes"]["PWM"]
    assert pwm["init"] == [
        ["dest", None],
        ["freq", "..."],
        ["duty_u16", "...", True],
        ["duty_ns", "...", True],
        ["invert", "...", True],
    ]
    assert set(pwm["methodes"]) == {"deinit", "duty_ns", "duty_u16", "freq", "init"}
    assert pwm["methodes"]["freq"] == [["value", "..."]]
    soft = machine["classes"]["SoftI2C"]
    assert soft["init"][:2] == [["scl", None], ["sda", None]]
    assert {"start", "stop", "readinto", "write", "scan"} <= set(soft["methodes"])
    assert soft["methodes"]["readinto"] == [["buf", None], ["nack", "True"]]
    spi = machine["classes"]["SoftSPI"]
    assert ["sck", None, True] in spi["init"] and spi["init"][0] == ["baudrate", "500000"]
    assert spi["constantes"] == ["LSB", "MSB"]
    assert machine["classes"]["WDT"]["methodes"] == {"feed": []}
    assert machine["classes"]["WDT"]["init"] == [["id", "0"], ["timeout", "5000"]]
    signal = machine["classes"]["Signal"]
    assert set(signal["methodes"]) == {"on", "off", "value"}


def test_firmware_build_needed_knows_the_api_files_mock():
    spec = importlib.util.spec_from_file_location(
        "firmware_build_needed", ROOT / "scripts" / "firmware_build_needed.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.build_needed(["scripts/micropython_api.py"])
    assert module.build_needed(["scripts/extract_api.py"])


def _blocks(api):
    """(where, block) of each part of the file that can have types."""
    for module, info in api["modules"].items():
        yield module, info
        for section in ("classes", "instances"):
            for name, content in info[section].items():
                yield f"{module}.{name}", content


def _shown_types(api):
    """(where, name, entry) of each "types" entry."""
    for where, block in _blocks(api):
        for name, entry in block.get("types", {}).items():
            yield where, name, entry


def _alternatives(api):
    for where, name, entry in _shown_types(api):
        for texts in [*entry.get("parametres", {}).values(), entry.get("retour", [])]:
            for text in texts:
                yield f"{where}.{name}", text
    for name, entry in api["types"].items():
        for text in entry["autres"]:
            yield name, text


def test_led_types_mock(api):
    types = api["modules"]["steami"]["classes"]["Led"]["types"]
    assert types["on"] == {"parametres": {"color": ["LedColor"]}, "retour": ["None"]}
    assert types["off"]["parametres"] == {"color": ["LedColor", "None"]}
    assert api["types"]["LedColor"] == {
        "valeurs": [["Led.RED", "steami"], ["Led.GREEN", "steami"], ["Led.BLUE", "steami"]],
        "autres": [],
    }


def test_types_name_what_the_block_has_mock(api):
    for where, block in _blocks(api):
        names = {"__init__", *block.get("methodes", block.get("fonctions", ()))}
        names |= set(block.get("proprietes", ()))
        assert set(block.get("types", {})) <= names, where
        for name, entry in block.get("types", {}).items():
            signature = block.get("methodes", block.get("fonctions", {})).get(name)
            if name == "__init__":
                signature = block["init"]
            known = {p[0].lstrip("*") for p in signature or []}
            assert set(entry) <= {"parametres", "retour"}, (where, name)
            assert set(entry.get("parametres", {})) <= known, (where, name)


def test_a_none_default_is_in_the_type_mock(api):
    for where, block in _blocks(api):
        lists = {**block.get("methodes", {}), **block.get("fonctions", {})}
        lists["__init__"] = block.get("init", [])
        for name, params in lists.items():
            known = block.get("types", {}).get(name, {}).get("parametres", {})
            for param in params:
                if param[1] == "None" and param[0] in known:
                    assert "None" in known[param[0]], (where, name, param[0])


def test_each_type_text_is_known_mock(api):
    classes = {f"{m}.{c}" for m, info in api["modules"].items() for c in info["classes"]}
    for where, text in _alternatives(api):
        assert "|" not in text and "Optional" not in text, (where, text)
        node = ast.parse(text, mode="eval").body
        for part in ast.walk(node):
            if isinstance(part, ast.Attribute):
                assert ast.unparse(part) in classes, (where, text)
        owners = {id(p.value) for p in ast.walk(node) if isinstance(p, ast.Attribute)}
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and id(part) not in owners:
                assert part.id in extract_api.PYTHON_TYPES | set(api["types"]), (where, text)


def test_values_can_be_imported_mock(api):
    for name, entry in api["types"].items():
        assert entry["valeurs"] or entry["autres"], name
        for text, module in entry["valeurs"]:
            if module is None:
                ast.literal_eval(text)
                continue
            info = api["modules"][module]
            first, _, member = text.partition(".")
            if member:
                assert member in info["classes"][first]["constantes"], (name, text)
            else:
                assert first in info["constantes"], (name, text)


def test_micropython_types_mock(api):
    modules = api["modules"]
    assert modules["random"]["types"]["randint"] == {
        "parametres": {"a": ["int"], "b": ["int"]},
        "retour": ["int"],
    }
    assert "retour" not in modules["random"]["types"]["choice"]  # any item: unknown
    assert modules["time"]["types"]["localtime"]["retour"] == [
        "tuple[int, int, int, int, int, int, int, int]"
    ]
    pin = modules["machine"]["classes"]["Pin"]["types"]
    assert pin["__init__"]["parametres"]["id"] == ["machine.Pin", "str"]
    assert pin["__init__"]["parametres"]["pull"] == ["PinPull", "None"]
    assert pin["value"] == {"parametres": {"value": ["int", "bool"]}, "retour": ["int", "None"]}
    assert "handler" not in pin["irq"]["parametres"]  # a callback: unknown
    assert api["types"]["PinMode"]["valeurs"][:2] == [
        ["Pin.OUT", "machine"],
        ["Pin.IN", "machine"],
    ]


# What the API file does not say: any value, a callback, or an object with no name there.
UNKNOWN_MICROPYTHON_TYPES = {
    "machine.Pin.irq(handler)",
    "machine.Pin.mapper ->",
    "machine.Pin.mapper(fun)",
    "machine.RTC.wakeup(callback)",
    "machine.Timer.__init__(callback)",
    "machine.Timer.init(callback)",
    "machine.UART.irq ->",
    "machine.UART.irq(handler)",
    "random.choice ->",
    "struct.pack(*v)",
    "struct.pack_into(*v)",
    "sys.exit(retval)",
    "sys.print_exception(exc)",
    "sys.print_exception(file)",
}


def test_micropython_functions_have_their_types_mock(api):
    unknown = set()
    for where, block in _blocks(api):
        if api["modules"][where.split(".")[0]]["source"] != "micropython":
            continue
        lists = {**block.get("methodes", {}), **block.get("fonctions", {})}
        if "init" in block:
            lists["__init__"] = block["init"]
        for name, params in lists.items():
            entry = block.get("types", {}).get(name, {})
            known = entry.get("parametres", {})
            unknown |= {f"{where}.{name}({p[0]})" for p in params if p[0].lstrip("*") not in known}
            if name != "__init__" and "retour" not in entry:
                unknown.add(f"{where}.{name} ->")
    assert unknown == UNKNOWN_MICROPYTHON_TYPES


@pytest.mark.parametrize(
    ("texts", "message"),
    [
        ({}, "types of"),
        ({"f": "a: int, b: int -> int", "g": "-> int"}, "types of"),
        ({"f": "a: int -> int"}, "not"),
        ({"f": "b: int, a: int -> int"}, "not"),
        ({"f": "a: int, b: int"}, "a result"),
        ({"f": "a: int, b: Nothing -> int"}, "Nothing"),
    ],
)
def test_the_table_types_follow_the_signatures_mock(texts, message):
    resolver = extract_api.Resolver(extract_api.Library())
    table = {"fonctions": {"f": "a, *, b=0"}}
    with pytest.raises(extract_api.ExtractError, match=message):
        extract_api._micropython_module(resolver, "m", table, {"fonctions": texts})


def test_a_wrong_name_of_micropython_fails_mock():
    for wrong in ("machine.Pin.UOT", "machine.Pni.OUT", "machine.OUT"):
        with pytest.raises(extract_api.ExtractError, match="is not a constant"):
            extract_api.Resolver(extract_api.Library())._named_values("T", [wrong], [])


TYPES_STUB = """
from typing import Annotated, Callable, Literal, NamedTuple, TypeAlias

from machine import Pin as Pin

Side: TypeAlias = Annotated[Literal["L", "R"], "chip.Side.LEFT", "chip.Side.RIGHT"]
Slot: TypeAlias = Literal[0] | Annotated[Literal["L"], "chip.Side.LEFT"]
Gain: TypeAlias = Annotated[Literal[1, 4], "chip.const.GAIN_1", "chip.const.GAIN_4"]
Spot: TypeAlias = Literal["N", "S"] | tuple[int, int]
Callback: TypeAlias = Callable[[int], object]

class PointFields(NamedTuple):
    x: float
    y: float
"""

TYPED_CHIP = """
from collections import namedtuple
from chip.const import GAIN_1

Point = namedtuple("Point", ("x", "y"))

class _Hidden(object):
    pass

class Base(object):
    LEFT = "L"

class Side:
    LEFT = Base.LEFT
    RIGHT = "R"

class Old(object):
    def old(self, n: int = 0) -> float: ...

class Chip(Old):
    def __init__(self, pin: "Pin | None" = None) -> None: ...
    def side(self, side: "Side_ | None" = None, *rest: int) -> "Point": ...
    def gain(self, gain: "Gain", at: "Spot") -> "list[Spot | None]": ...
    def call(self, f: "Callback", n: int, s: "Slot" = 0) -> "_Hidden": ...
    def bare(self, n): ...
    @property
    def width(self) -> int: ...
    @staticmethod
    def make() -> "Chip": ...
    again = side

def whole(a: "tuple[Chip, int]") -> bytes: ...
"""


@pytest.fixture
def typed_chip(tmp_path):
    """A small typed library: function(stub, source) -> its API."""

    def build(stub=TYPES_STUB, source=TYPED_CHIP):
        package = tmp_path / "lib" / "chip" / "chip"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text(source.replace("Side_", "SideName"))
        (package / "const.py").write_text(
            "from micropython import const\nGAIN_1 = const(1)\nGAIN_4 = const(4)\n"
        )
        types = tmp_path / "types.pyi"
        types.write_text(stub.replace("Side: Type", "SideName: Type"))
        return extract_api.extraire(tmp_path / "lib", "v1", types)

    return build


def test_types_of_a_class_mock(typed_chip):
    api = typed_chip()
    chip = api["modules"]["chip"]
    types = chip["classes"]["Chip"]["types"]
    assert types["__init__"] == {"parametres": {"pin": ["machine.Pin", "None"]}}
    assert types["side"] == {
        "parametres": {"side": ["SideName", "None"], "rest": ["int"]},
        "retour": ["chip.Point"],
    }
    assert types["again"] == types["side"]
    assert types["old"] == {"parametres": {"n": ["int"]}, "retour": ["float"]}
    # a union inside a container: the container alone
    assert types["gain"] == {"parametres": {"gain": ["Gain"], "at": ["Spot"]}, "retour": ["list"]}
    # a callback and a private class are unknown: no key
    assert types["call"] == {"parametres": {"n": ["int"], "s": ["Slot"]}}
    assert "bare" not in types
    assert types["width"] == {"retour": ["int"]}
    assert types["make"] == {"retour": ["chip.Chip"]}
    assert chip["types"]["whole"] == {
        "parametres": {"a": ["tuple[chip.Chip, int]"]},
        "retour": ["bytes"],
    }
    assert chip["classes"]["Point"]["types"] == {
        "__init__": {"parametres": {"x": ["float"], "y": ["float"]}},
        "x": {"retour": ["float"]},
        "y": {"retour": ["float"]},
    }


def _without_micropython(api):
    """The declared types, without those of the table of MicroPython."""
    return {
        name: entry
        for name, entry in api["types"].items()
        if "machine" not in {module for _, module in entry["valeurs"]}
    }


def test_declared_types_mock(typed_chip):
    api = typed_chip()
    assert _without_micropython(api) == {
        "SideName": {"valeurs": [["Side.LEFT", "chip"], ["Side.RIGHT", "chip"]], "autres": []},
        "Spot": {"valeurs": [["'N'", None], ["'S'", None]], "autres": ["tuple[int, int]"]},
        "Slot": {"valeurs": [["0", None], ["Side.LEFT", "chip"]], "autres": []},
        # its constants are in chip.const, which no program finds in this file
        "Gain": {"valeurs": [], "autres": ["int"]},
    }


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("chip.Side.LEFT", "chip.Side.TOP", "Side.TOP"),
        ("chip.const.GAIN_4", "chip.const.GAIN_9", "GAIN_9"),
        ('["L", "R"]', '["L", "X"]', "values"),
        ('["L", "R"]', '["L"]', "values"),
        ("    y: float\n", "", "PointFields"),
    ],
)
def test_a_wrong_declaration_fails_mock(typed_chip, old, new, message):
    assert old in TYPES_STUB
    with pytest.raises(extract_api.ExtractError, match=message):
        typed_chip(stub=TYPES_STUB.replace(old, new))


def test_an_undeclared_type_fails_mock(typed_chip):
    with pytest.raises(extract_api.ExtractError, match="Gian"):
        typed_chip(source=TYPED_CHIP.replace('"Gain"', '"Gian"'))


def test_without_annotations_no_types_mock(typed_chip):
    api = typed_chip(source="class Chip(object):\n    def on(self, n): ...\n")
    assert _without_micropython(api) == {}
    assert "types" not in api["modules"]["chip"]["classes"]["Chip"]
