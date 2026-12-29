"""Build the typing stubs of lib/, for the completion of VS Code (Pylance) and pyright.

Usage: python3 scripts/build_stubs.py [--out .build/stubs] [--version 0.95.0]

Writes the source tree of the package micropython-steami-stubs: one .pyi for each
module that a program can import on the board, with the signatures, the types and
the docstrings of lib/, and the pyproject.toml of the package. `make stubs`
then builds the wheel, which release.yml publishes on PyPI.

stubgen (mypy) reads the sources and writes the stubs. What it cannot know is
added after:

- the type names that lib/ writes in quotes ("ButtonName") are declared in
  typings/__builtins__.pyi, which only this repository reads: the file goes in
  the package as _steami_types.pyi, and each stub imports the names it uses;
- a constant keeps its value (RED: Final = "RED"), so that Led.RED is accepted
  where "RED" is, and shown by the editor: stubgen only says that it is a str;
- an object made by the module (Steami = _Board()) gets its class;
- the names that steami and jacdac load on demand (__getattr__) become imports,
  found as scripts/extract_api.py finds them for the online editor.

bluetooth and aioble, which the firmware has but not micropython-stm32-stubs, are
copied from stubs/ (see its README).
"""

import argparse
import ast
import re
import shutil
import sys
from pathlib import Path

from mypy.stubgen import main as stubgen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_api import Library, Resolver  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
COPIED = ROOT / "stubs"
TYPES_FILE = ROOT / "typings" / "__builtins__.pyi"
TYPES_MODULE = "_steami_types"

PYPROJECT = """[build-system]
requires = ["hatchling==1.33.0"]
build-backend = "hatchling.build"

[project]
name = "micropython-steami-stubs"
version = "{version}"
description = "Typing stubs of the MicroPython modules of the STeaMi board."
readme = "README.md"
# MIT: bluetooth and aioble, from micropython-stubs.
license = "GPL-3.0-or-later AND MIT"
license-files = ["LICENSE-micropython-stubs.md"]
requires-python = ">=3.10"
# machine, framebuf... that the stubs use, and time, network... of MicroPython.
dependencies = ["micropython-stm32-stubs>=1.24"]

[project.urls]
Homepage = "https://www.steami.cc/"
Repository = "https://github.com/steamicc/micropython-steami-lib"
Documentation = "https://wiki.steami.cc/"

# The .pyi files at the root: a program imports bme280, jacdac...
[tool.hatch.build.targets.wheel]
include = ["*.pyi"]
"""

README = """# micropython-steami-stubs

Typing stubs of the MicroPython modules frozen in the firmware of the
[STeaMi](https://www.steami.cc/) board: `steami`, `steami_screen`, `jacdac` and the
drivers (`bme280`, `vl53l1x`...), with `bluetooth` and `aioble`. With them, VS Code (Pylance) and pyright complete and
check a program written for the board. They contain no code to run.

In the folder of the project:

```bash
pip install --target typings micropython-steami-stubs
```

VS Code and pyright read the folder `typings` by default, before the modules of the
Python of the computer. With a plain `pip install`, they would read `time` and `gc` there,
and report `time.sleep_ms` or `gc.mem_free` as unknown.

The stubs of MicroPython itself (`machine`...) come with it, from
[micropython-stm32-stubs](https://pypi.org/project/micropython-stm32-stubs/).

The modules are on the board, not on the computer: to hide the warning "could not be
resolved from source", set `reportMissingModuleSource` to `none`
(`python.analysis.diagnosticSeverityOverrides` in VS Code).

The version is the one of
[micropython-steami-lib](https://github.com/steamicc/micropython-steami-lib), whose
sources give the stubs. Those of `bluetooth` and `aioble` come from
[micropython-stubs](https://github.com/josverl/micropython-stubs), by Jos Verlinde (MIT).
"""


def type_names(types_file=TYPES_FILE):
    """The names that typings/__builtins__.pyi declares or imports."""
    names = set()
    for node in ast.parse(types_file.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.AnnAssign):
            names.add(node.target.id)
        elif isinstance(node, ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.asname for alias in node.names if alias.asname)
    return names


def _bound(tree):
    """The names that a stub defines or imports at its top level."""
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef)):
            names.add(node.name)
        elif isinstance(node, ast.AnnAssign):
            names.add(node.target.id)
        elif isinstance(node, ast.Assign):
            names.update(target.id for target in node.targets)
    return names


def with_types(stub, names):
    """The text of a stub, with the import of the type names it uses."""
    tree = ast.parse(stub)
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    wanted = sorted((used & names) - _bound(tree))
    if not wanted:
        return stub
    return f"from {TYPES_MODULE} import {', '.join(wanted)}\n{stub}"


def _value(resolver, path, node):
    """The value of a constant as source text, or None when it is not a simple one."""
    if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "const":
        node = node.args[0]
    if isinstance(node, ast.Name):  # AVG_2 = AVG_2 in a class, from the const module
        found = resolver.resolve(path, node.id)
        if not found or found[0] not in ("const", "call"):  # NAME = 2, NAME = const(2)
            return None
        return _value(resolver, found[2], found[1].value)
    try:
        value = ast.literal_eval(node)
    except ValueError:
        return None
    items = value if isinstance(value, tuple) else (value,)  # a colour is a tuple
    return ast.unparse(node) if all(isinstance(item, (int, str)) for item in items) else None


def _bodies(tree):
    """(None, the body of the file), then (name, body) of each class."""
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    return [(None, tree.body), *((node.name, node.body) for node in classes)]


def _name(node):
    """The name that a statement gives a value or a type to, or None."""
    target = node.targets[0] if isinstance(node, ast.Assign) else getattr(node, "target", None)
    return getattr(target, "id", None)


def _declaration(resolver, path, node):
    """What a stub writes after the name of an assignment of the source, or None."""
    if _name(node).isupper():
        value = _value(resolver, path, node.value)
        if value is not None:
            return f": Final = {value}"
    if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
        found = resolver.resolve(path, node.value.func.id)
        if found and found[0] == "class":  # Steami = _Board()
            return f": {node.value.func.id}"
    return None


def with_values(stub, resolver, path):
    """The text of a stub, with the constants and the objects of its source, at `path`."""
    declarations = {
        (owner, _name(node)): _declaration(resolver, path, node)
        for owner, body in _bodies(resolver.tree(path))
        for node in body
        if isinstance(node, ast.Assign) and _name(node)
    }
    lines = stub.splitlines(keepends=True)
    for owner, body in _bodies(ast.parse(stub)):
        for node in body:
            text = declarations.get((owner, _name(node)))
            if text:
                lines[node.lineno - 1] = f"{' ' * node.col_offset}{_name(node)}{text}\n"
    return "from typing import Final\n" + "".join(lines)


def lazy_imports(resolver, module):
    """The imports of the names that a module loads on demand."""
    path = resolver.library.files[module]
    places = {file: name for name, file in resolver.library.files.items()}
    lines = []
    for name in resolver.lazy_table(path):
        _, _, where = resolver.definition(path, name)
        lines.append(f"from {places[where]} import {name} as {name}\n")
    return "".join(sorted(lines))


def build(lib, out, version):
    """Write the source tree of the package in the folder `out`, emptied first."""
    library = Library(lib)
    resolver = Resolver(library)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    sources = [str(path) for path in library.files.values()]
    stubgen(["--include-docstrings", "--quiet", "--output", str(out), *sources])

    names = type_names()
    for module, source in library.files.items():
        stub = out.joinpath(*module.split("."))
        stub = stub / "__init__.pyi" if source.name == "__init__.py" else stub.with_suffix(".pyi")
        text = with_values(stub.read_text(encoding="utf-8"), resolver, source)
        imports = lazy_imports(resolver, module) if module in library.roots else ""
        if imports:
            # Any other name is an error on the board: the stub must not accept it.
            text = imports + re.sub(r"^def __getattr__\(.*\n", "", text, flags=re.MULTILINE)
        stub.write_text(with_types(text, names), encoding="utf-8")
    shutil.copy(COPIED / "bluetooth.pyi", out)
    shutil.copytree(COPIED / "aioble", out / "aioble")
    shutil.copy(COPIED / "LICENSE.md", out / "LICENSE-micropython-stubs.md")
    shutil.copy(TYPES_FILE, out / f"{TYPES_MODULE}.pyi")
    (out / "pyproject.toml").write_text(PYPROJECT.format(version=version), encoding="utf-8")
    (out / "README.md").write_text(README, encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lib", default=ROOT / "lib", type=Path)
    parser.add_argument("--out", default=ROOT / ".build" / "stubs", type=Path)
    parser.add_argument("--version", default="0.0.0.dev0")
    args = parser.parse_args(argv)
    build(args.lib, args.out, args.version.removeprefix("v"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
