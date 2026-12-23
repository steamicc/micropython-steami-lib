"""The names that MicroPython has on the board, read in the firmware that was built.

The online editor reports a name that does not exist, time.monotonic(), while one
types. For that it needs every name of a module: a list with a hole would report
a correct program. So the list is not written by hand: it is read in the name
tables of firmware.elf, and kept in scripts/firmware_names.json, which
scripts/extract_api.py copies into the API file of a release. The pull request
workflow (firmware.yml) fails when the file differs from the firmware it built.

Read:

- the names of Python (the module builtins) and of each module in C, in the
  tables of the ELF file, whose layout is the one of MicroPython v1.29.0
  (py/qstr.h, py/obj.h, py/objmodule.c);
- the modules in Python frozen over a module in C (time adds strftime to it), in
  their sources in the fork: the ELF only has their bytecode.

Not read: what MicroPython computes (sys.path, sys.ps1, sys.ps2), the members of
the classes, the modules that are only in Python (asyncio, the drivers), and what
the compiler or the start of a program gives without an import: const, __debug__,
the types of viper, __file__, and machine and pyb after the default boot.py.

Anything that is not understood stops the script: never a shorter list. The
standard library is enough.

Usage: python3 scripts/firmware_names.py <firmware.elf> [--fork .build/micropython-steami]
           [--check]
       (writes scripts/firmware_names.json, or, with --check, fails when it differs)
"""

import argparse
import ast
import json
import re
import struct
import sys
from pathlib import Path
from typing import NamedTuple

NAMES_FILE = Path(__file__).parent / "firmware_names.json"

POOLS = "mp_qstr_frozen_const_pool"  # the last one: each has the address of the one before
TABLES = ("mp_builtin_module_table", "mp_builtin_extensible_module_table")
# The modules that compute some names, as the build of MicroPython lists them, next to
# the ELF file: the compiler may leave this short table out of it.
COMPUTING_FILE = Path("genhdr") / "moduledefs.h"
COMPUTING = re.compile(
    r"^#define MICROPY_MODULE_DELEGATIONS \\\n(.*?)^// MICROPY_MODULE_DELEGATIONS$", re.M | re.S
)
COMPUTED = ("sys",)
GETATTR = "__getattr__"
FROZEN = "mp_frozen_names"
PYTHON = "builtins"
# The program: its names are in RAM.
MAIN = "__main__"
STDLIB = Path("lib") / "micropython-lib" / "python-stdlib"

QSTR_POOL_WORDS = 6  # prev, total_prev_len, alloc, len, hashes, lengths; then the strings
PT_LOAD = 1
WRITABLE = 2
SHT_SYMTAB = 2


class NamesError(Exception):
    """The firmware, or a source, is not what this script knows how to read."""


class Elf(NamedTuple):
    symbols: dict  # {name: (address, size)}
    segments: list  # [(address, bytes)], without what is in RAM

    def symbol(self, name):
        if name not in self.symbols:
            raise NamesError(f"no symbol {name} in the firmware")
        return self.symbols[name]

    def data(self, address, size=None):
        """The bytes at this address: size of them, or up to the end of the segment."""
        for start, data in self.segments:
            offset = address - start
            if 0 <= offset < len(data) and offset + (size or 1) <= len(data):
                return data[offset : None if size is None else offset + size]
        raise NamesError(f"0x{address:08x} is not in the firmware image")

    def words(self, address, count):
        return struct.unpack(f"<{count}I", self.data(address, 4 * count)) if count else ()

    def text(self, address):
        return self.data(address).split(b"\0", 1)[0].decode()


def read_elf(path):
    """The symbols and the content of a 32-bit little-endian ELF file."""
    data = Path(path).read_bytes()
    if data[:6] != b"\x7fELF\1\1":
        raise NamesError(f"{path}: not a 32-bit little-endian ELF file")
    segments_at, sections_at = struct.unpack_from("<II", data, 28)
    segment_size, segment_count, section_size, section_count = struct.unpack_from("<4H", data, 42)
    segments = []
    for i in range(segment_count):
        kind, offset, address, _, size, _, flags = struct.unpack_from(
            "<7I", data, segments_at + i * segment_size
        )
        if kind == PT_LOAD and size and not flags & WRITABLE:
            segments.append((address, data[offset : offset + size]))
    sections = [
        struct.unpack_from("<10I", data, sections_at + i * section_size)
        for i in range(section_count)
    ]
    symbols = {}
    for _, kind, _, _, offset, size, link, *_ in sections:
        if kind != SHT_SYMTAB:
            continue
        strings = sections[link][4]
        for at in range(offset, offset + size, 16):
            name_at, address, length = struct.unpack_from("<3I", data, at)
            start = strings + name_at
            symbols[data[start : data.index(b"\0", start)].decode()] = (address, length)
    return Elf(symbols, segments)


def _qstrs(elf):
    """The interned strings of the firmware, by number."""
    pools = []
    address = elf.symbol(POOLS)[0]
    while address:
        previous, total, _, count = elf.words(address, 4)
        # The top bit of the second word says that the pool is sorted.
        total &= 0x7FFFFFFF
        strings = elf.words(address + 4 * QSTR_POOL_WORDS, count)
        pools.append((total, [elf.text(s) for s in strings]))
        address = previous
    found = []
    for total, texts in reversed(pools):
        if total != len(found):
            raise NamesError(f"a pool of strings starts at {total}, not {len(found)}")
        found += texts
    return found


def _pairs(elf, address, count, qstrs):
    """[(name, value)] of a table whose keys are interned strings."""
    words = elf.words(address, 2 * count)
    pairs = []
    for key, value in zip(words[::2], words[1::2]):
        if key & 7 != 2 or key >> 3 >= len(qstrs):
            raise NamesError(f"0x{key:08x} is not the name of an entry")
        pairs.append((qstrs[key >> 3], value))
    return pairs


def module_names(elf):
    """{module: [names]} of the modules in C, sorted, builtins included."""
    qstrs = _qstrs(elf)
    modules = {}
    for table in TABLES:
        address, size = elf.symbol(table)
        for name, module in _pairs(elf, address, size // 8, qstrs):
            if name == MAIN:
                continue
            try:
                (members,) = elf.words(module + 4, 1)
                _, used, _, entries = elf.words(members, 4)
                # The three low bits are flags of the map.
                pairs = _pairs(elf, entries, used >> 3, qstrs)
            except NamesError as error:
                raise NamesError(f"module {name}: {error}") from error
            found = {member for member, _ in pairs}
            if GETATTR in found:
                raise NamesError(f"module {name} computes some of its names")
            modules[name] = sorted(found)
    return dict(sorted(modules.items()))


def check_computed(elf_path):
    """Fail when another module than those of COMPUTED computes some of its names."""
    path = Path(elf_path).parent / COMPUTING_FILE
    listed = path.is_file() and COMPUTING.search(path.read_text(encoding="utf-8"))
    if not listed:
        raise NamesError(f"{path} does not list the modules that compute names")
    found = re.findall(r"&mp_module_(\w+)", listed[1])
    if len(found) != listed[1].count("{") or set(found) - set(COMPUTED):
        raise NamesError(f"{path}: these modules compute some of their names: {listed[1]}")


def _source_names(path, module, in_c):
    """The names that the source of a frozen module gives, those of the module in C too."""
    found = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found |= {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)}
        elif isinstance(node, ast.Import):
            found |= {a.asname or a.name.partition(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.names[0].name != "*":
            found |= {a.asname or a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module == f"u{module}":
            # The module in C, under the name that nothing hides.
            found |= {n for n in in_c if not n.startswith("_")}
        elif not isinstance(node, ast.Expr):
            raise NamesError(f"{path}, line {node.lineno}: which names does this give?")
    if GETATTR in found:
        raise NamesError(f"{path} computes some of its names")
    return found


def frozen_names(elf, fork, modules):
    """{module: [names]} of the modules in C that a frozen module in Python hides."""
    address, _ = elf.symbol(FROZEN)
    files = elf.data(address).split(b"\0\0", 1)[0].decode().split("\0")
    found = {}
    for module, in_c in modules.items():
        for file in (f"{module}.py", f"{module}/__init__.py"):
            if file not in files:
                continue
            path = Path(fork) / STDLIB / module / file
            if not path.is_file():
                raise NamesError(f"{file} is frozen in the firmware, but {path} is not there")
            found[module] = sorted(_source_names(path, module, in_c))
    return found


def firmware_names(elf_path, fork):
    """{"python": [names], "modules": {name: [public names]}} of the firmware."""
    check_computed(elf_path)
    elf = read_elf(elf_path)
    modules = module_names(elf)
    if PYTHON not in modules:
        raise NamesError(f"no module {PYTHON} in the firmware")
    modules.update(frozen_names(elf, fork, modules))
    python = modules.pop(PYTHON)
    public = {m: [n for n in found if not n.startswith("_")] for m, found in modules.items()}
    return {"python": python, "modules": public}


def serialise(found):
    """The file text: a name on each line, so that a change is easy to read."""
    return json.dumps(found, indent=2, sort_keys=True) + "\n"


def differences(kept, found):
    """Texts naming what the firmware has more or less than the file."""
    kept = {PYTHON: kept["python"], **kept["modules"]}
    found = {PYTHON: found["python"], **found["modules"]}
    texts = []
    for module in sorted({*kept, *found}):
        if module not in found:
            texts.append(f"{module}: not in the firmware any more")
            continue
        before, now = set(kept.get(module, ())), set(found[module])
        if module not in kept:
            texts.append(f"{module}: a new module")
        texts += [f"{module}: + {name}" for name in sorted(now - before)]
        texts += [f"{module}: - {name}" for name in sorted(before - now)]
    return texts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("elf", type=Path)
    parser.add_argument("--fork", default=Path(".build/micropython-steami"), type=Path)
    parser.add_argument("--file", default=NAMES_FILE, type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    found = firmware_names(args.elf, args.fork)
    if args.check:
        changes = differences(json.loads(args.file.read_text(encoding="utf-8")), found)
        if changes:
            print("\n".join(changes))
            print(f"{args.file} is not the one of this firmware. Run")
            print("make micropython-update micropython-firmware firmware-names")
            print("then read what changes, and commit the file.")
            return 1
    else:
        args.file.write_text(serialise(found), encoding="utf-8")
    print(f"{args.file}: {len(found['python'])} names of Python, {len(found['modules'])} modules")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except NamesError as error:
        sys.exit(f"firmware_names: {error}")
