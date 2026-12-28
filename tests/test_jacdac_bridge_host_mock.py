"""Host tests of the Jacdac exchange buffer, built with the gcc of the host.

Contract: docs/superpowers/specs/2026-12-28-jacdac-usb-bridge-design.md.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

JACDAC = Path(__file__).parent.parent / "lib" / "jacdac"
CASES = [
    "layout",
    "silent_until_read",
    "first_frame",
    "queue_order",
    "queue_full",
    "late_interrupt",
    "sizes",
    "bad_sizes",
    "restart",
]


@pytest.fixture(scope="module")
def host_binary(tmp_path_factory):
    gcc = shutil.which("gcc")
    assert gcc is not None, "gcc is needed to build the host tests of lib/jacdac/cmod"
    binary = tmp_path_factory.mktemp("jacdac_bridge") / "test_bridge"
    flags = ["-std=c99", "-O2", "-Wall", "-Wextra", "-Werror"]
    sources = [JACDAC / "tests" / "host" / "test_bridge.c", JACDAC / "cmod" / "jacdac_bridge.c"]
    command = [gcc, *flags, f"-I{JACDAC / 'cmod'}", "-o", str(binary), *map(str, sources)]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    return binary


@pytest.mark.parametrize("case", CASES)
def test_exchange_buffer_mock(host_binary, case):
    result = subprocess.run(
        [str(host_binary), case], capture_output=True, text=True, check=False, timeout=30
    )
    assert result.returncode == 0, f"{case}: {result.stdout}{result.stderr}"
