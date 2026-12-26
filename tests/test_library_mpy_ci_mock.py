"""The CI builds the .mpy files of the installable libraries and the release attaches them.

firmware.yml compiles them on every pull request that builds the firmware, so
a size or arch problem fails there; release.yml compiles them at the tag and
attaches each file (what lib/*/package.json points `mip` to), the zip of the
Jacdac library and a SHA256SUMS covering them and the firmware.
"""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
PACKAGES = sorted((ROOT / "lib").glob("*/package*.json"))


def _steps(workflow, job):
    data = yaml.safe_load((WORKFLOWS / workflow).read_text(encoding="utf-8"))
    return data["jobs"][job]["steps"]


def _index(steps, text):
    return next(i for i, step in enumerate(steps) if text in str(step.get("run", "")))


def _build_index(steps):
    return next(
        i
        for i, step in enumerate(steps)
        if step.get("uses") == "./.github/actions/build-micropython-firmware"
    )


def test_pull_requests_build_the_library_mpy_mock():
    steps = _steps("firmware.yml", "firmware")
    build = _build_index(steps)
    library = _index(steps, "make library-mpy")
    assert library > build
    assert steps[library]["if"] == steps[build]["if"]


def test_release_builds_the_library_mpy_at_the_tag_mock():
    steps = _steps("release.yml", "micropython-firmware")
    library = _index(steps, "make library-mpy")
    assert library > _build_index(steps)
    assert 'VERSION="v${{ needs.release.outputs.new-release-version }}"' in steps[library]["run"]


def test_release_attaches_every_file_mip_installs_mock():
    steps = _steps("release.yml", "micropython-firmware")
    upload = steps[_index(steps, "gh release upload")]["run"]
    assert PACKAGES
    for package in PACKAGES:
        for place, _ in json.loads(package.read_text(encoding="utf-8"))["urls"]:
            assert place.endswith(".mpy")
            assert (package.parent / place.replace(".mpy", ".py")).exists()
    assert ".build/library-mpy/*.mpy" in upload
    assert "jacdac-mpy-${VERSION}.zip" in upload
    assert "SHA256SUMS" in upload


def test_sha256sums_covers_firmware_zip_and_mpy_mock():
    steps = _steps("release.yml", "micropython-firmware")
    run = steps[_index(steps, "sha256sum")]["run"]
    for part in (
        "steami-micropython-firmware-${VERSION}.hex",
        "steami-micropython-firmware-${VERSION}.bin",
        "jacdac-mpy-${VERSION}.zip",
        "*.mpy",
        "> SHA256SUMS",
    ):
        assert part in run
