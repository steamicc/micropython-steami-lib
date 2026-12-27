"""Host tests of the portable C of the IMP34DT05 module (filter, level, FFT, blocks).

The C files of lib/im34dt05/cmod/ that hold no MicroPython or HAL code are
built with the gcc of the host, together with lib/im34dt05/tests/host/test_host.c,
and each case of test_host.c runs against the golden vectors of golden.txt
(produced by the Arduino driver, see the spec's Annex A).
"""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).parent.parent
CMOD = REPO / "lib" / "im34dt05" / "cmod"
HOST = REPO / "lib" / "im34dt05" / "tests" / "host"
GOLDEN = HOST / "golden.txt"

SOURCES = [
    HOST / "test_host.c",
    CMOD / "im34dt05_filter.c",
    CMOD / "im34dt05_level.c",
    CMOD / "im34dt05_fft.c",
    CMOD / "im34dt05_isr.c",
]

CFLAGS = [
    "-std=c99",
    "-O2",
    "-Wall",
    "-Wextra",
    "-Werror",
    "-fno-tree-loop-distribute-patterns",
]

CASES = [
    "tables",
    "saturation",
    "block_sizes",
    "stride",
    "dc",
    "volume_gain",
    "mute",
    "filter_golden",
    "fft_golden",
    "fft_bad_sizes",
    "level_golden",
    "level_halves",
    "dropped",
    "window_change",
    "window_clamp",
    "ring",
    "slot_detect",
    "first_level",
    "slot_forced",
    "volume_change",
    "slot_change_level",
    "stack_fits",
]


def _build(out_dir):
    """Compile test_host.c and the module's portable C; return (result, binary)."""
    gcc = shutil.which("gcc")
    assert gcc is not None, "gcc is needed to build the host tests of lib/im34dt05/cmod"
    binary = Path(out_dir) / "test_host"
    command = [
        gcc,
        *CFLAGS,
        f"-I{CMOD}",
        "-o",
        str(binary),
        *[str(source) for source in SOURCES],
        "-lm",
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    return result, binary


@pytest.fixture(scope="session")
def host_binary(tmp_path_factory):
    result, binary = _build(tmp_path_factory.mktemp("im34dt05_host"))
    assert result.returncode == 0, result.stdout + result.stderr
    return binary


def test_host_c_builds_mock(tmp_path):
    result, binary = _build(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert binary.exists()


@pytest.mark.parametrize("case", CASES)
def test_host_c_case_mock(host_binary, case):
    result = subprocess.run(
        [str(host_binary), case, str(GOLDEN)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr)
    assert result.returncode == 0, f"case {case} failed:\n{result.stdout}{result.stderr}"
