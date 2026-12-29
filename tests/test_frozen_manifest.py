"""Verify each driver under lib/ is declared in the upstream frozen manifest.

Catches silent regressions where a driver is accidentally removed from, or
forgotten in, the STEAM32_WB55RG board manifest in `steamicc/micropython-steami`.
"""

import ast
import io
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

import pytest

LIB_DIR = Path(__file__).parent.parent / "lib"

# Keep this branch in sync with MICROPYTHON_BRANCH in env.mk.
MANIFEST_URL = os.environ.get(
    "STEAMI_FIRMWARE_MANIFEST_URL",
    "https://raw.githubusercontent.com/steamicc/micropython-steami/"
    "stm32-steami-rev1d-final/ports/stm32/boards/STEAM32_WB55RG/manifest.py",
)

STEAMI_LIBRARY = "micropython-steami-lib"


def _extract_required_drivers(source):
    """Parse a board manifest and return the set of driver names required
    from `micropython-steami-lib`. Uses the AST so the check is resilient to
    quoting, spacing, and extra keyword arguments."""
    tree = ast.parse(source)
    required = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        if node.func.id != "require":
            continue
        library = None
        for kw in node.keywords:
            if kw.arg == "library" and isinstance(kw.value, ast.Constant):
                library = kw.value.value
        if library != STEAMI_LIBRARY:
            continue
        if node.args and isinstance(node.args[0], ast.Constant):
            name = node.args[0].value
            if isinstance(name, str):
                required.add(name)
    return required


def _fetch(url, tries=4, pause_s=2):
    """Return the text at url, with new tries when the server or the network fails.

    A 4xx answer is final, except 408 and 429. The pause doubles at each try.
    """
    while True:
        tries -= 1
        try:
            with urlopen(url, timeout=10) as resp:
                return resp.read().decode("utf-8")
        except HTTPError as exc:
            if tries == 0 or (exc.code < 500 and exc.code not in {408, 429}):
                raise
        except OSError:  # URLError and timeouts included
            if tries == 0:
                raise
        time.sleep(pause_s)
        pause_s *= 2


@pytest.fixture(scope="session")
def frozen_drivers():
    """Fetch the upstream manifest once per session and return the set of
    driver names required from micropython-steami-lib.

    Without a network the tests are skipped on a computer, but fail in the CI."""
    try:
        content = _fetch(MANIFEST_URL)
    except HTTPError as exc:
        hint = (
            "GitHub is unavailable: run the job again later."
            if exc.code >= 500 or exc.code in {408, 429}
            else "The branch or path may have moved — update "
            "MANIFEST_URL in tests/test_frozen_manifest.py."
        )
        pytest.fail(f"HTTP {exc.code} while fetching {MANIFEST_URL}: {exc.reason}. {hint}")
    except OSError as exc:
        if os.environ.get("CI"):
            pytest.fail(f"cannot fetch {MANIFEST_URL}: {exc}")
        pytest.skip(f"cannot fetch upstream manifest: {exc}")
    return _extract_required_drivers(content)


@pytest.fixture
def server(monkeypatch):
    """A fake urlopen() that gives the answers of the list, and the pauses of the test."""
    answers, pauses = [], []

    def fake_urlopen(url, timeout):
        answer = answers.pop(0)
        if isinstance(answer, int):
            raise HTTPError(url, answer, "error", None, None)
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer)

    monkeypatch.setitem(globals(), "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", pauses.append)
    return answers, pauses


@pytest.mark.parametrize("failure", [503, 429, URLError("no route"), TimeoutError()])
def test_mock_fetch_tries_again(server, failure):
    answers, pauses = server
    answers += [failure, failure, b"text"]
    assert _fetch("url") == "text"
    assert pauses == [2, 4]


def test_mock_fetch_gives_up_after_four_tries(server):
    answers, pauses = server
    answers += [503] * 5
    with pytest.raises(HTTPError):
        _fetch("url")
    assert len(answers) == 1
    assert pauses == [2, 4, 8]


def test_mock_fetch_does_not_insist_on_a_missing_file(server):
    answers, pauses = server
    answers += [404, b"text"]
    with pytest.raises(HTTPError):
        _fetch("url")
    assert pauses == []


def _discover_driver_dirs():
    return sorted(d for d in LIB_DIR.iterdir() if d.is_dir())


_driver_dirs = _discover_driver_dirs()


@pytest.mark.parametrize(
    "driver_dir",
    _driver_dirs,
    ids=[d.name for d in _driver_dirs],
)
def test_driver_is_frozen_in_firmware_mock(driver_dir, frozen_drivers):
    """Each driver under lib/ must be required in the upstream firmware manifest.

    To intentionally ship a driver outside the firmware, add an empty
    `lib/<driver>/.not-frozen` marker (optionally containing a one-line reason).
    """
    not_frozen = driver_dir / ".not-frozen"
    if not_frozen.exists():
        reason = not_frozen.read_text(encoding="utf-8").strip() or "marked .not-frozen"
        pytest.skip(f"{driver_dir.name}: {reason}")

    assert driver_dir.name in frozen_drivers, (
        f"{driver_dir.name} is not required in the frozen manifest "
        f"({MANIFEST_URL}). Add "
        f'require("{driver_dir.name}", library="micropython-steami-lib") '
        f"to the upstream manifest, or add a lib/{driver_dir.name}/.not-frozen "
        f"marker if the driver is intentionally not shipped."
    )
