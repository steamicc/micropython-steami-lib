"""Tests of scripts/api_coverage.py, on a small library, then on lib/ itself."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

_spec = importlib.util.spec_from_file_location(
    "api_coverage", ROOT / "scripts" / "api_coverage.py"
)
api_coverage = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api_coverage)

DEVICE = """
class _Base:
    def reset(self):
        pass

class Alpha(_Base):
    def read(self):
        pass

    def _hidden(self):
        pass

def to_raw(value):
    return value
"""


@pytest.fixture
def project(tmp_path):
    """A library with one driver, `alpha`, and no test."""
    package = tmp_path / "lib" / "alpha" / "alpha"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("from alpha.device import Alpha, to_raw\n")
    (package / "device.py").write_text(DEVICE)
    for folder in ("scenarios", "vectors"):
        (tmp_path / "tests" / folder).mkdir(parents=True)
    return tmp_path


def _missing(project):
    return api_coverage.uncovered(project / "lib", project / "tests")[1].get("alpha", [])


def _add_test(project, code, name="test_other_mock.py"):
    (project / "tests" / name).write_text(code)


def test_everything_public_is_missing_without_tests(project):
    assert api_coverage.uncovered(project / "lib", project / "tests") == (
        3,
        {"alpha": ["Alpha.read", "_Base.reset", "to_raw"]},
    )


def test_a_mock_test_covers_what_it_calls(project):
    _add_test(project, "from alpha import Alpha, to_raw\nAlpha().read()\nto_raw(1)\n")
    assert _missing(project) == ["_Base.reset"]


def test_the_name_of_the_file_names_the_module(project):
    _add_test(project, "def test(drv):\n    drv.Alpha().reset()\n", "test_alpha_reset_mock.py")
    assert _missing(project) == ["Alpha.read", "to_raw"]


def test_a_call_on_something_else_does_not_count(project):
    _add_test(project, "from beta import Beta\nBeta().read()\n")
    _add_test(project, "import alpha\nopen('x').read()\n", "test_third_mock.py")
    assert "Alpha.read" in _missing(project)


def test_a_mention_is_not_a_call(project):
    _add_test(project, '"""Alpha of alpha: read, reset, to_raw."""\n')
    assert len(_missing(project)) == 3


def test_a_name_in_a_string_counts_with_getattr_only(project):
    code = 'from alpha import Alpha\nNAMES = ["read"]\n'
    _add_test(project, code)
    assert "Alpha.read" in _missing(project)
    _add_test(project, code + "getattr(Alpha(), NAMES[0])()\n")
    assert "Alpha.read" not in _missing(project)


def test_a_script_for_the_board_is_parsed(project):
    _add_test(project, 'SCRIPT = """\n    from alpha import Alpha\n    Alpha().read()\n"""\n')
    assert "Alpha.read" not in _missing(project)


def test_scenarios_and_vectors_count(project):
    (project / "tests" / "scenarios" / "alpha.yaml").write_text(
        "driver: alpha\ndriver_class: Alpha\ntests:\n"
        "  - {name: one, action: call, method: read}\n"
        "  - {name: two, action: script, script: 'result = dev.reset()'}\n"
    )
    assert _missing(project) == ["to_raw"]
    (project / "tests" / "scenarios" / "alpha.yaml").unlink()
    vectors = {"driver": "alpha", "cases": [{"steps": [{"call": "read"}, {"set": {}}]}]}
    (project / "tests" / "vectors" / "alpha.json").write_text(json.dumps(vectors))
    assert _missing(project) == ["_Base.reset", "to_raw"]


def test_the_limit_makes_the_command_fail(project, capsys):
    folders = ["--lib", str(project / "lib"), "--tests", str(project / "tests")]
    assert api_coverage.main(folders) == 0
    assert "0 of 3" in capsys.readouterr().out
    assert api_coverage.main([*folders, "--max-uncovered", "3"]) == 0
    assert api_coverage.main([*folders, "--max-uncovered", "2"]) == 1


def test_the_library_is_read():
    total, missing = api_coverage.uncovered(ROOT / "lib", ROOT / "tests")
    assert total > 600
    assert set(missing) <= {folder.name for folder in (ROOT / "lib").iterdir()}
    # Known calls: a scenario, vectors, and a method inherited by the Jacdac modules.
    names = {name for package in missing.values() for name in package}
    assert not names & {"BME280.temperature", "WSEN_PADS.enable_low_pass", "Module.identify"}
