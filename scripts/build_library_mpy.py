"""Build the libraries that a board can install as .mpy files, and check them.

A library under lib/ is installable when it has a package.json, the list that
`mip` reads: the place of each file on the board, and the release asset it
comes from. A release holds no folders, so wsen_pads/device.mpy is attached as
wsen_pads.device.mpy. This script writes every asset in one folder, and the zip
of the Jacdac library.

lib/jacdac has one more list for each board other than the STeaMi,
package-<port>.json, with the port of this board in the place of the STeaMi's:
`mpremote mip install .../lib/jacdac/package-<port>.json`. A file that several
lists name is built once. The zip only holds the files of the STeaMi.

The files are compiled by the mpy-cross of the firmware's own MicroPython:
those of NATIVE with viper for their architecture, every other file as bytecode only
(no -march), which loads on any firmware with .mpy version 6.

Usage: python3 scripts/build_library_mpy.py --mpy-cross PATH [--lib lib]
           [--out .build/library-mpy] [--version vX.Y.Z]
"""

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

JACDAC = "jacdac"
# Files with native code -> -march of mpy-cross, and its number in py/persistentcode.h.
NATIVE = {
    "gc9a01.device.mpy": ("armv7emsp", 7),
    "jacdac_native.mpy": ("armv7emsp", 7),
    "steami_screen.gc9a01.mpy": ("armv7emsp", 7),
}
# What every program loads, with the "jacdac.mpy" file: in_base().
BASE = ("jacdac_byteport.", "jacdac_native", "jacdac_port_")
BASE_BUDGET = 10752  # bytes, the base files of one package together
MODULE_BUDGET = 1536  # bytes, each other file of the Jacdac library


def installable(lib):
    """Folders of lib that a board can install, sorted."""
    return sorted(package.parent for package in lib.glob("*/package.json"))


def packages(folder):
    """Lists that `mip` can read in a library: package.json, then those of other boards."""
    return [folder / "package.json", *sorted(folder.glob("package-*.json"))]


def places(package):
    """Places on the board of the files of one list."""
    return [place for place, _ in json.loads(package.read_text(encoding="utf-8"))["urls"]]


def all_places(folder):
    """Places of the files of a library, whatever the board, each one once."""
    return sorted({place for package in packages(folder) for place in places(package)})


def in_base(name):
    """Whether every program that uses Jacdac loads this file."""
    return name == "jacdac.mpy" or name.startswith(BASE)


def asset(place):
    """Name of the release asset of a file: a release holds no folders."""
    return place.replace("/", ".")


def mpy_arch(data):
    """Native architecture of a .mpy file (0: bytecode only)."""
    return data[2] >> 2


def check(files):
    """Problems of a set of .mpy files (name -> bytes); empty when all is well."""
    problems = []
    for name, data in sorted(files.items()):
        if len(data) < 4 or data[:1] != b"M" or data[1] != 6:
            problems.append(f"{name}: not a .mpy file of version 6")
            continue
        arch = mpy_arch(data)
        march, expected = NATIVE.get(name, ("bytecode only", 0))
        if arch != expected:
            problems.append(f"{name}: arch {arch}, expected {expected} ({march})")
    return problems


def check_jacdac_size(files):
    """Files of one Jacdac package over their size budget; empty when all is well."""
    problems = [
        f"{name}: {len(data)} bytes, over the {MODULE_BUDGET}-byte budget"
        for name, data in sorted(files.items())
        if not in_base(name) and len(data) > MODULE_BUDGET
    ]
    names = sorted(name for name in files if in_base(name))
    base = sum(len(files[name]) for name in names)
    if base > BASE_BUDGET:
        problems.append(f"{' + '.join(names)}: {base} bytes, over the {BASE_BUDGET}-byte budget")
    return problems


def compile_library(mpy_cross, folder, out):
    """Compile the files of a library into out; return asset name -> bytes."""
    files = {}
    for place in all_places(folder):
        source = folder / Path(place).with_suffix(".py")
        target = out / asset(place)
        # -s: the name shown in a traceback, the place on the board and not the path here.
        command = [str(mpy_cross), "-O3", "-s", str(Path(place).with_suffix(".py"))]
        if target.name in NATIVE:
            command.append(f"-march={NATIVE[target.name][0]}")
        command += ["-o", str(target), str(source)]
        subprocess.run(command, check=True)
        files[target.name] = target.read_bytes()
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mpy-cross", required=True, type=Path)
    parser.add_argument("--lib", default=Path("lib"), type=Path)
    parser.add_argument("--out", default=Path(".build/library-mpy"), type=Path)
    parser.add_argument("--version", default="dev")
    args = parser.parse_args(argv)

    args.out.mkdir(parents=True, exist_ok=True)
    for old in args.out.glob("*.mpy"):
        old.unlink()  # the release attaches every .mpy file of the folder
    problems = []
    libraries = {}
    for folder in installable(args.lib):
        files = libraries[folder.name] = compile_library(args.mpy_cross, folder, args.out)
        print(f"{folder.name}: {sum(map(len, files.values()))} bytes")
        for name, data in sorted(files.items()):
            print(f"  {name:28} {len(data):6} bytes  arch {mpy_arch(data)}")
        problems += check(files)
    jacdac = [  # the files of each package, the STeaMi's first
        {asset(place): libraries[JACDAC][asset(place)] for place in places(package)}
        for package in packages(args.lib / JACDAC)
    ]
    for files in jacdac:
        problems += check_jacdac_size(files)
    for problem in dict.fromkeys(problems):  # a file in two packages is reported once
        print(f"::error::{problem}")
    if problems:
        return 1

    archive = args.out / f"jacdac-mpy-{args.version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        for name, data in sorted(jacdac[0].items()):
            zipped.writestr(name, data)
    print(f"Written {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
