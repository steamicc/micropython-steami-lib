"""Tests of scripts/set_version.py and of the release configuration that runs it.

Every lib/*/manifest.py and lib/*/package*.json has the version of pyproject.toml. semantic-release
writes both, then commits the files listed in the assets of .releaserc.json: a
file left out of that list would be written, then lost.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts.set_version import set_version

ROOT = Path(__file__).parent.parent
METADATA = sorted([*ROOT.glob("lib/*/manifest.py"), *ROOT.glob("lib/*/package*.json")])

# A new driver has this version until its first release: the version of
# pyproject.toml would be out of date as soon as another release comes first.
NOT_RELEASED = "0.0.1"


def _pyproject_version(root):
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    return re.search(r'^version = "([^"]*)"', text, re.MULTILINE).group(1)


def _version(path):
    return re.search(r'\bversion"?[=:] ?"([^"]*)"', path.read_text(encoding="utf-8")).group(1)


def _plugin(name):
    config = json.loads((ROOT / ".releaserc.json").read_text(encoding="utf-8"))
    return next(p[1] for p in config["plugins"] if isinstance(p, list) and p[0] == name)


@pytest.fixture
def copy(tmp_path):
    """A copy of the files that the release changes, and of the script."""
    for path in (ROOT / "pyproject.toml", ROOT / "scripts" / "set_version.py", *METADATA):
        target = tmp_path / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, target)
    return tmp_path


@pytest.mark.parametrize("path", METADATA, ids=lambda path: str(path.relative_to(ROOT / "lib")))
def test_a_driver_has_the_version_of_the_library(path):
    assert _version(path) in (_pyproject_version(ROOT), NOT_RELEASED)


def test_release_command_writes_every_version(copy):
    command = _plugin("@semantic-release/exec")["prepareCmd"]
    command = command.replace("${nextRelease.version}", "12.34.56")
    subprocess.run(command, shell=True, check=True, cwd=copy)
    paths = [copy / path.relative_to(ROOT) for path in METADATA]
    assert {path.name for path in paths} >= {"manifest.py", "package.json"}
    assert {_version(path) for path in paths} == {"12.34.56"}
    assert _pyproject_version(copy) == "12.34.56"


def test_release_commit_has_every_file_written(copy):
    assets = _plugin("@semantic-release/git")["assets"]
    committed = {path for pattern in assets for path in copy.glob(pattern)}
    assert set(set_version(copy, "12.34.56")) <= committed


def test_only_the_version_changes(copy):
    set_version(copy, "12.34.56")
    for path in (ROOT / "pyproject.toml", *METADATA):
        before = path.read_text(encoding="utf-8").splitlines()
        after = (copy / path.relative_to(ROOT)).read_text(encoding="utf-8").splitlines()
        assert len(before) == len(after)
        changed = [new for old, new in zip(before, after) if old != new]
        assert len(changed) == 1
        assert "version" in changed[0]


@pytest.mark.parametrize("version", ["v1.2.3", "1.2", "", '1.2.3"'])
def test_a_wrong_version_is_refused(copy, version):
    with pytest.raises(ValueError, match="not an X"):
        set_version(copy, version)


def test_nothing_is_written_when_a_manifest_has_no_version(copy):
    before = _pyproject_version(copy)
    (copy / "lib" / "bme280" / "manifest.py").write_text('package("bme280")\n')
    with pytest.raises(ValueError, match="0 versions found"):
        set_version(copy, "12.34.56")
    assert _pyproject_version(copy) == before
