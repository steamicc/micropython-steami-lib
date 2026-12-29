"""Each mock scenario loads its driver without help from another test.

A driver that imports another one (daplink_flash needs daplink_bridge) must
name it under `dependencies:` in its scenario. Without it, the scenario passes
only when an earlier test of the same process has loaded that other driver.
"""

import sys
from pathlib import Path

import pytest

from tests.runner.executor import cleanup_driver
from tests.test_scenarios import iter_scenario_tests, make_mock_instance

LIB_DIR = Path(__file__).parent.parent / "lib"


def mock_scenarios():
    """Return the scenarios with at least one mock test, once each."""
    scenarios = []
    for param in iter_scenario_tests():
        scenario, _, mode = param.values
        if mode == "mock" and scenario not in scenarios:
            scenarios.append(scenario)
    return scenarios


def lib_modules():
    """Return the loaded modules that come from lib/."""
    return {
        name: module
        for name, module in sys.modules.items()
        if LIB_DIR in Path(getattr(module, "__file__", None) or "/").parents
    }


@pytest.fixture
def fresh_process(monkeypatch):
    """Hide the drivers that earlier tests left in sys.path and sys.modules."""
    monkeypatch.setattr(sys, "path", [p for p in sys.path if LIB_DIR not in Path(p).parents])
    hidden = lib_modules()
    for name in hidden:
        del sys.modules[name]
    yield
    for name in lib_modules():
        del sys.modules[name]
    sys.modules.update(hidden)


@pytest.mark.parametrize("scenario", mock_scenarios(), ids=lambda s: s.get("name", s["driver"]))
def test_scenario_loads_alone(scenario, fresh_process):
    dependencies = scenario.get("dependencies", ())
    try:
        make_mock_instance(scenario)
    finally:
        cleanup_driver(scenario["driver"], scenario.get("module_name"), dependencies)


def test_cleanup_removes_the_dependencies(fresh_process):
    scenario = next(s for s in mock_scenarios() if s["driver"] == "daplink_flash")
    make_mock_instance(scenario)
    assert "daplink_bridge" in sys.modules
    cleanup_driver("daplink_flash", dependencies=scenario["dependencies"])
    assert not [name for name in sys.modules if name.startswith("daplink_")]
