"""Minimum DAPLink release of the hardware scenarios.

A scenario, or one of its tests, may name the first DAPLink firmware release
it needs, by the number N of the release name YYYY-MM-DD.N:

    min_daplink_release: 5   # 2026-11-29.5 or a later release

The value on a test replaces the one of its scenario. A hardware test is
skipped when the firmware is older, or does not report its version. Release
0 is a local build of the firmware: it is taken as recent enough. Mock tests
do not use the board and are never filtered.

The version is read on the board by ``DaplinkBridge.firmware_version()`` of
lib/daplink_bridge, so the runner sends no I2C command of its own.
"""

import subprocess

FIELD = "min_daplink_release"

# Runs on the board with lib/ mounted at /remote. The lib/ copy of
# daplink_bridge goes first on sys.path, before a frozen one that may not
# have firmware_version().
DETECT_SCRIPT = """\
import sys
sys.path.insert(0, '/remote/daplink_bridge')
from machine import I2C
from daplink_bridge import DaplinkBridge
result = DaplinkBridge(I2C("I2CINT")).firmware_version()
"""


def parse_min_release(value, where=FIELD):
    """Return the release number of a YAML ``min_daplink_release`` value, or None.

    None (field absent) means every firmware. Raise ValueError unless the
    value is an int >= 1.
    """
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(
            f"{where}: {FIELD} must be a release number N >= 1 "
            f"(the N of YYYY-MM-DD.N), got {value!r}"
        )
    return value


def required_min_release(scenario, test):
    """Return the minimum DAPLink release of a test (test value first), or None."""
    if FIELD in test:
        return parse_min_release(test[FIELD], f"test {test.get('name')!r}")
    name = scenario.get("name", scenario.get("driver"))
    return parse_min_release(scenario.get(FIELD), f"scenario {name!r}")


def release_name(version):
    """Return the name of a (release, date) version, as firmware_release_name()."""
    release, date = version
    if release == 0:
        return "dev"
    return f"{date // 10000:04d}-{date // 100 % 100:02d}-{date % 100:02d}.{release}"


def skip_reason(minimum, version):
    """Return why a hardware test is skipped with this firmware, or None.

    ``minimum`` is the release number the test needs (None: no need);
    ``version`` is what firmware_version() returned on the board.
    """
    if minimum is None:
        return None
    wanted = f"needs DAPLink release {minimum} or later"
    if version is None:
        return (
            f"{wanted}, this firmware does not report its version "
            "(older than the GET_VERSION command, or no answer from the bridge)"
        )
    release = version[0]
    if release == 0 or release >= minimum:
        return None
    return f"{wanted}, this firmware is {release_name(version)}"


def detect_version(bridge, lib_dir):
    """Return firmware_version() of the board as a (release, date) tuple, or None.

    ``bridge`` is an MpremoteBridge; ``lib_dir`` is the local lib/ folder,
    mounted on the board. Return None when the firmware does not report its
    version, or when the board does not run the script or gives an
    unexpected answer.
    """
    try:
        answer = bridge.run_raw_script(DETECT_SCRIPT, mount_dir=lib_dir)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return None
    if (
        isinstance(answer, list)
        and len(answer) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) for v in answer)
    ):
        return tuple(answer)
    return None
