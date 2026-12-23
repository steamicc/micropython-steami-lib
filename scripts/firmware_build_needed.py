"""Tell whether a pull request has to build the MicroPython firmware.

Reads the paths changed by the pull request, separated by NUL bytes, on stdin
and prints `build=true` or `build=false`, a line for $GITHUB_OUTPUT.

The list must come from `--no-renames`: with rename detection, a driver moved
out of lib/ would only list its destination and the build would be skipped.

Usage: git diff --name-only --no-renames -z HEAD^1 HEAD \\
           | python3 scripts/firmware_build_needed.py
"""

import sys

# Everything the release build (`make micropython-firmware` in release.yml)
# reads from this repository: the frozen drivers and their manifests, the
# build rules, the version script, the API table and its extractor (firmware.yml
# checks the table against the fork's MicroPython version), the names of MicroPython
# (checked against the firmware) and the workflows and
# action that run them.
FIRMWARE_DIRECTORIES = ("lib/", ".github/actions/build-micropython-firmware/")
FIRMWARE_FILES = frozenset(
    {
        "Makefile",
        "env.mk",
        "scripts/write_firmware_version.py",
        "scripts/firmware_build_needed.py",
        "scripts/check_isr_in_ram.py",
        "scripts/micropython_api.py",
        "scripts/extract_api.py",
        "scripts/firmware_names.py",
        "scripts/firmware_names.json",
        ".github/workflows/firmware.yml",
        ".github/workflows/release.yml",
    }
)


def build_needed(paths):
    """Return True when one of `paths` is an input of the firmware build."""
    for path in paths:
        path = path.strip()
        if path in FIRMWARE_FILES or path.startswith(FIRMWARE_DIRECTORIES):
            return True
    return False


def main():
    paths = sys.stdin.read().split("\0")
    print(f"build={'true' if build_needed(paths) else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
