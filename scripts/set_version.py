"""Write the release version into pyproject.toml and the metadata of each driver of lib/.

Usage: python3 scripts/set_version.py 0.95.0

The metadata are lib/*/manifest.py (frozen modules) and lib/*/package*.json
(mip packages). semantic-release runs it before the release commit (prepareCmd of
.releaserc.json), and `make bump` before its own. The version is the one of
pyproject.toml, without the "v" of the tag. A file without exactly one version
fails the run, before anything is written.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_VERSION = re.compile(r"\d+\.\d+\.\d+")

# The version field of the [project] table, the one of metadata(), and the one of mip.
_IN_PYPROJECT = re.compile(r'^version = "[^"]*"', re.MULTILINE)
_IN_MANIFEST = re.compile(r'\bversion="[^"]*"')
_IN_PACKAGE = re.compile(r'"version": "[^"]*"')


def _replaced(path, pattern, text):
    content, count = pattern.subn(text, path.read_text(encoding="utf-8"))
    if count != 1:
        raise ValueError(f"{path}: {count} versions found, 1 expected")
    return content


def set_version(root, version):
    """Write version in the files of root and return their paths."""
    if not _VERSION.fullmatch(version):
        raise ValueError(f"not an X.Y.Z version: {version!r}")
    pyproject = root / "pyproject.toml"
    contents = {pyproject: _replaced(pyproject, _IN_PYPROJECT, f'version = "{version}"')}
    for manifest in sorted(root.glob("lib/*/manifest.py")):
        contents[manifest] = _replaced(manifest, _IN_MANIFEST, f'version="{version}"')
    for package in sorted(root.glob("lib/*/package*.json")):
        contents[package] = _replaced(package, _IN_PACKAGE, f'"version": "{version}"')
    for path, content in contents.items():
        path.write_text(content, encoding="utf-8")
    return list(contents)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        paths = set_version(ROOT, sys.argv[1])
    except ValueError as error:
        sys.exit(f"Error: {error}")
    print(f"Version {sys.argv[1]} written in {len(paths)} files.")
