"""Build the libraries that a board can install as .mpy files, and check them.

A library under lib/ is installable when it has a package.json, the list that
`mip` reads: the place of each file on the board, and the release asset it
comes from. A release holds no folders, so wsen_pads/device.mpy is attached as
wsen_pads.device.mpy. This script writes every asset in one folder, and the zip
of the Jacdac library.

The files are compiled by the mpy-cross of the firmware's own MicroPython:
jacdac_native.py with viper for armv7emsp, every other file as bytecode only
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
NATIVE = "jacdac_native.mpy"
BASE = ("jacdac.mpy", "jacdac_byteport.mpy", NATIVE, "jacdac_port_stm32wb.mpy")
ARCH_ARMV7EMSP = 7  # MP_NATIVE_ARCH_ARMV7EMSP in py/persistentcode.h
BASE_BUDGET = 8704  # bytes, the files of BASE together: what every program loads
MODULE_BUDGET = 1536  # bytes, each other file of the Jacdac library


def installable(lib):
    """Folders of lib that a board can install, sorted."""
    return sorted(package.parent for package in lib.glob("*/package.json"))


def places(folder):
    """Places on the board of the files of a library, from its package.json."""
    package = json.loads((folder / "package.json").read_text(encoding="utf-8"))
    return [place for place, _ in package["urls"]]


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
        if name == NATIVE and arch != ARCH_ARMV7EMSP:
            problems.append(f"{name}: arch {arch}, expected {ARCH_ARMV7EMSP} (armv7emsp)")
        elif name != NATIVE and arch != 0:
            problems.append(f"{name}: arch {arch}, expected 0 (bytecode only)")
    return problems


def check_jacdac_size(files):
    """Jacdac files over their size budget; empty when all is well."""
    problems = [
        f"{name}: {len(data)} bytes, over the {MODULE_BUDGET}-byte budget"
        for name, data in sorted(files.items())
        if name not in BASE and len(data) > MODULE_BUDGET
    ]
    base = sum(len(files.get(name, b"")) for name in BASE)
    if base > BASE_BUDGET:
        problems.append(f"{' + '.join(BASE)}: {base} bytes, over the {BASE_BUDGET}-byte budget")
    return problems


def compile_library(mpy_cross, folder, out):
    """Compile the files of a library into out; return asset name -> bytes."""
    files = {}
    for place in places(folder):
        source = folder / Path(place).with_suffix(".py")
        target = out / asset(place)
        # -s: the name shown in a traceback, the place on the board and not the path here.
        command = [str(mpy_cross), "-O3", "-s", str(Path(place).with_suffix(".py"))]
        if target.name == NATIVE:
            command.append("-march=armv7emsp")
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
    problems += check_jacdac_size(libraries[JACDAC])
    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        return 1

    archive = args.out / f"jacdac-mpy-{args.version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        for name, data in sorted(libraries[JACDAC].items()):
            zipped.writestr(name, data)
    print(f"Written {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
