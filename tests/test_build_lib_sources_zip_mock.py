"""scripts/build_lib_sources_zip.py attaches the Python sources of lib/ to a release."""

import hashlib
import importlib.util
import os
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "build_lib_sources_zip.py"


def _load():
    spec = importlib.util.spec_from_file_location("build_lib_sources_zip", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_lib(root):
    files = {
        "alpha/manifest.py": "package('alpha')",
        "alpha/README.md": "doc",
        "alpha/alpha/__init__.py": "A = 1",
        "alpha/alpha/device.py": "B = 2",
        "alpha/alpha/notes.txt": "not python",
        "alpha/examples/demo.py": "print('demo')",
        "alpha/tests/test_a.py": "pass",
        "beta/manifest.py": "package('beta')",
        "beta/beta.py": "C = 3",
        "beta/beta_native.py": "D = 4",
        "beta/package.json": "{}",
        "beta/examples/run.py": "pass",
        "ble/README.md": "no code",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _names(zip_path):
    with zipfile.ZipFile(zip_path) as archive:
        return archive.namelist()


def test_archive_root_is_the_board_lib_mock(tmp_path):
    lib = tmp_path / "lib"
    _fake_lib(lib)
    out = tmp_path / "out.zip"
    _load().build(lib, out)
    assert _names(out) == ["alpha/__init__.py", "alpha/device.py", "beta.py", "beta_native.py"]


def test_same_path_in_two_drivers_is_an_error_mock(tmp_path):
    lib = tmp_path / "lib"
    _fake_lib(lib)
    (lib / "gamma").mkdir()
    (lib / "gamma" / "beta.py").write_text("X = 1", encoding="utf-8")
    with pytest.raises(ValueError, match=r"beta\.py"):
        _load().build(lib, tmp_path / "out.zip")


def test_two_builds_have_the_same_sha256_mock(tmp_path):
    lib = tmp_path / "lib"
    _fake_lib(lib)
    first = tmp_path / "first.zip"
    _load().build(lib, first)

    other = tmp_path / "other"
    _fake_lib(other)
    for i, path in enumerate(sorted(other.rglob("*"))):
        os.utime(path, (1_000_000_000 + i * 7, 1_100_000_000 + i * 13))
        if path.is_file():
            path.chmod(0o600 if i % 2 else 0o755)
    second = tmp_path / "second.zip"
    old = os.umask(0o077)
    try:
        _load().build(other, second)
    finally:
        os.umask(old)

    assert (
        hashlib.sha256(first.read_bytes()).hexdigest()
        == hashlib.sha256(second.read_bytes()).hexdigest()
    )
    with zipfile.ZipFile(first) as archive:
        for info in archive.infolist():
            assert info.date_time == (1980, 1, 1, 0, 0, 0)
            assert info.external_attr >> 16 == 0o100644


def test_real_lib_archive_mock(tmp_path):
    out = tmp_path / "out.zip"
    _load().build(ROOT / "lib", out)
    names = _names(out)
    assert names == sorted(names)
    for expected in ("steami/__init__.py", "gc9a01/device.py", "jacdac.py", "jacdac_native.py"):
        assert expected in names
    assert any(name.startswith("wsen_hids/") for name in names)
    for name in names:
        assert name.endswith(".py")
        assert name != "manifest.py"
        assert not name.startswith(("examples/", "tests/"))
        assert "/examples/" not in name
        assert "/tests/" not in name


def test_release_attaches_the_sources_zip_mock():
    import yaml

    steps = yaml.safe_load((ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8"))[
        "jobs"
    ]["micropython-firmware"]["steps"]
    build = [s for s in steps if "make lib-sources" in str(s.get("run", ""))]
    assert build
    assert 'VERSION="v${{ needs.release.outputs.new-release-version }}"' in build[0]["run"]
    attach = next(s for s in steps if "gh release upload" in str(s.get("run", "")))["run"]
    assert attach.count("steami-lib-sources-${VERSION}.zip") >= 3  # cp, sha256sum, upload
