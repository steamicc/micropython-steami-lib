"""Build the Jacdac library (lib/jacdac) as .mpy files, check them and zip them.

The library is not frozen in the firmware: it ships as .mpy files next to the
firmware of each release. They are compiled by the mpy-cross of the firmware's
own MicroPython: jacdac_native.py with viper for armv7emsp, every other file as
bytecode only (no -march), which loads on any firmware with .mpy version 6.

Usage: python3 scripts/build_jacdac_mpy.py --mpy-cross PATH [--src lib/jacdac]
           [--out .build/jacdac-mpy] [--version vX.Y.Z]
"""

import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

NATIVE = "jacdac_native.mpy"
BASE = ("jacdac.mpy", NATIVE)
ARCH_ARMV7EMSP = 7  # MP_NATIVE_ARCH_ARMV7EMSP in py/persistentcode.h
BASE_BUDGET = 7168  # bytes, jacdac.mpy + jacdac_native.mpy
MODULE_BUDGET = 1536  # bytes, each module file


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
        if name not in BASE and len(data) > MODULE_BUDGET:
            problems.append(f"{name}: {len(data)} bytes, over the {MODULE_BUDGET}-byte budget")
    base = sum(len(files.get(name, b"")) for name in BASE)
    if base > BASE_BUDGET:
        problems.append(f"jacdac.mpy + {NATIVE}: {base} bytes, over the {BASE_BUDGET}-byte budget")
    return problems


def compile_all(mpy_cross, src, out):
    """Compile every .py file of src into out; return name -> bytes."""
    out.mkdir(parents=True, exist_ok=True)
    files = {}
    for source in sorted(src.glob("*.py")):
        target = out / (source.stem + ".mpy")
        command = [str(mpy_cross), "-O3"]
        if target.name == NATIVE:
            command.append("-march=armv7emsp")
        command += ["-o", str(target), str(source)]
        subprocess.run(command, check=True)
        files[target.name] = target.read_bytes()
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mpy-cross", required=True, type=Path)
    parser.add_argument("--src", default=Path("lib/jacdac"), type=Path)
    parser.add_argument("--out", default=Path(".build/jacdac-mpy"), type=Path)
    parser.add_argument("--version", default="dev")
    args = parser.parse_args(argv)

    files = compile_all(args.mpy_cross, args.src, args.out)
    for name, data in sorted(files.items()):
        print(f"{name:24} {len(data):6} bytes  arch {mpy_arch(data)}")
    base = sum(len(files.get(name, b"")) for name in BASE)
    print(f"{'bus and bases':24} {base:6} bytes  (budget {BASE_BUDGET})")

    problems = check(files)
    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        return 1

    archive = args.out / f"jacdac-mpy-{args.version}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        for name, data in sorted(files.items()):
            zipped.writestr(name, data)
    print(f"Written {archive}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
