"""Tests for the composite action that builds the MicroPython firmware.

The action sets MICROPY_GIT_TAG and MICROPY_GIT_HASH before invoking
`make micropython-firmware` so MicroPython's py/makeversionhdr.py writes the
release tag and this library's commit into mpversion.h instead of falling back
to the fork's commit hash with `-dirty`.
"""

import os
import stat
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).parent.parent
ACTION = REPO / ".github" / "actions" / "build-micropython-firmware" / "action.yml"
FIRMWARE_WORKFLOW = REPO / ".github" / "workflows" / "firmware.yml"
RELEASE_WORKFLOW = REPO / ".github" / "workflows" / "release.yml"


def _steps():
    action = yaml.safe_load(ACTION.read_text(encoding="utf-8"))
    return action["runs"]["steps"]


def _build_step():
    return next(step for step in _steps() if "micropython-firmware" in step.get("run", ""))


def _version_step():
    return next(step for step in _steps() if "write_firmware_version.py" in step.get("run", ""))


def test_version_is_validated_before_building():
    steps = _steps()
    assert steps.index(_version_step()) < steps.index(_build_step())


def test_build_step_passes_version_input_as_micropy_git_tag():
    step = _build_step()
    assert step.get("env", {}).get("MICROPY_GIT_TAG") == "${{ inputs.version }}"


def test_build_step_exports_library_commit_as_micropy_git_hash(tmp_path):
    """Run the action's build script with a stub make to verify the exported env."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "ci@example.org"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "ci"], cwd=repo, check=True)
    (repo / "README.md").write_text("test\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)

    expected_hash = subprocess.run(
        ["git", "rev-parse", "--short=10", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    capture = tmp_path / "captured.txt"
    fake_make = bin_dir / "make"
    fake_make.write_text(
        f'#!/usr/bin/env bash\nprintf "%s\\n%s\\n" "${{MICROPY_GIT_TAG:-}}" "${{MICROPY_GIT_HASH:-}}" > "{capture}"\n',
        encoding="utf-8",
    )
    fake_make.chmod(fake_make.stat().st_mode | stat.S_IXUSR)

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
    env["MICROPY_GIT_TAG"] = "v0.63.6"
    env.pop("MICROPY_GIT_HASH", None)

    step = _build_step()
    subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", step["run"]],
        cwd=repo,
        env=env,
        check=True,
    )

    tag, commit_hash = capture.read_text(encoding="utf-8").splitlines()
    assert tag == "v0.63.6"
    assert commit_hash == expected_hash
    assert len(commit_hash) == 10


def test_workflows_use_the_firmware_build_action_with_version():
    firmware = yaml.safe_load(FIRMWARE_WORKFLOW.read_text(encoding="utf-8"))
    fw_step = next(
        step
        for step in firmware["jobs"]["firmware"]["steps"]
        if step.get("uses") == "./.github/actions/build-micropython-firmware"
    )
    assert fw_step["with"]["version"] == "v0.0.0"

    release = yaml.safe_load(RELEASE_WORKFLOW.read_text(encoding="utf-8"))
    rel_step = next(
        step
        for step in release["jobs"]["micropython-firmware"]["steps"]
        if step.get("uses") == "./.github/actions/build-micropython-firmware"
    )
    assert rel_step["with"]["version"] == "v${{ needs.release.outputs.new-release-version }}"
