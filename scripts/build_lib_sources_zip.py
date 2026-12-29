"""Zip the Python sources of lib/ as the /lib folder of the board.

The online editor's simulator runs the real drivers, so each release attaches
their sources. The root of the archive is /lib: the packages inside each
lib/<driver>/ (steami/__init__.py, gc9a01/device.py, ...) and the top-level
modules of a driver such as lib/jacdac (jacdac.py, jacdac_native.py, ...).
Only .py files; no examples, tests, manifest.py or README. Two drivers giving
the same path is an error. The archive is reproducible: sorted names, a fixed
date and fixed permissions, so two builds of one commit have the same sha256.

Usage: python3 scripts/build_lib_sources_zip.py [--lib lib]
           [--out .build/lib-sources/steami-lib-sources-dev.zip]
"""

import argparse
import sys
import zipfile
from pathlib import Path

EXCLUDED_DIRS = {"examples", "tests", "__pycache__"}
EXCLUDED_FILES = {"manifest.py"}
DATE = (1980, 1, 1, 0, 0, 0)  # the earliest date a zip can hold
MODE = 0o100644 << 16  # regular file, rw-r--r--


def collect(lib):
    """Map archive path -> source file for every driver of lib."""
    found = {}
    for driver in sorted(p for p in Path(lib).iterdir() if p.is_dir()):
        for source in sorted(driver.rglob("*.py")):
            relative = source.relative_to(driver)
            if EXCLUDED_DIRS & set(relative.parts[:-1]) or relative.name in EXCLUDED_FILES:
                continue
            if (
                len(relative.parts) > 1
                and not (driver / relative.parts[0] / "__init__.py").exists()
            ):
                continue  # a folder that is not a package (cmod, ...)
            name = relative.as_posix()
            if name in found:
                raise ValueError(f"{name}: given by both {found[name]} and {source}")
            found[name] = source
    return found


def build(lib, out):
    """Write the archive of lib to out; return the list of archive paths."""
    files = collect(lib)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = MODE
            info.create_system = 3
            archive.writestr(info, files[name].read_bytes())
    return sorted(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lib", default=Path("lib"), type=Path)
    parser.add_argument(
        "--out", default=Path(".build/lib-sources/steami-lib-sources-dev.zip"), type=Path
    )
    args = parser.parse_args(argv)
    try:
        names = build(args.lib, args.out)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"{args.out}: {len(names)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
