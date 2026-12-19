"""Describe the public API of the library as a JSON file, for the online editor.

The editor python.steami.cc downloads steami-api-<version>.json, attached to
each release, to complete and explain what a program types. Two sources:

- "lib": the sources of lib/. A module is named as a program imports it
  (wsen_hids, not wsen-hids). Its public names are those a program can import
  from it: for a package, the names of its lazy table (_SUBMODULES of steami,
  _MODULES of jacdac) and of its __all__; for a flat module, what it defines.
- "stubs": a closed list of MicroPython modules, read from the stubs of
  micropython-stm32-stubs (pinned to the exact version of the firmware's
  MicroPython, with micropython-stdlib-stubs, in the "api" extra).

Nothing is imported: the sources are only parsed, so no board is needed. A
name that cannot be found fails the run instead of being left out.

Usage: python3 scripts/extract_api.py [--lib lib] [--stubs DIR]
           [--out .build/api/steami-api-dev.json] [--version dev]
"""

import argparse
import ast
import importlib.metadata
import json
import sys
from pathlib import Path

FORMAT = 1
MICROPYTHON = "1.29.0"  # the firmware's MicroPython; the stubs of that version are pinned

# Modules taken from the stubs: the closed list, with the names kept (None: all).
STUB_MODULES = {
    "time": None,
    "random": None,
    "math": None,
    "machine": ("Pin", "ADC", "I2C", "SPI", "UART", "Timer", "RTC"),
    # The stubs of struct and sys come from CPython's typeshed and carry names
    # MicroPython does not have (Struct, getrefcount, audit...): only what the
    # MicroPython documentation lists is kept.
    "struct": ("calcsize", "pack", "pack_into", "unpack", "unpack_from"),
    "gc": None,
    "sys": (
        "argv",
        "atexit",
        "byteorder",
        "exit",
        "implementation",
        "maxsize",
        "modules",
        "path",
        "platform",
        "print_exception",
        "stderr",
        "stdin",
        "stdout",
        "tracebacklimit",
        "version",
        "version_info",
    ),
}

LAZY_TABLES = ("_SUBMODULES", "_MODULES")
PROPERTY_PARTS = ("setter", "getter", "deleter")


class ExtractError(Exception):
    """A name of the API cannot be described: the file would be wrong."""


def stubs_dir():
    """Folder where the stubs are installed (their distribution, not a guess)."""
    try:
        dist = importlib.metadata.distribution("micropython-stm32-stubs")
    except importlib.metadata.PackageNotFoundError as error:
        raise ExtractError(
            'micropython-stm32-stubs is not installed: pip install ".[api]"'
        ) from error
    return Path(str(dist.locate_file("")))


def _parse(path):
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _public(name):
    return not name.startswith("_")


def _decorator_names(node):
    names = set()
    for decorator in node.decorator_list:
        if isinstance(decorator, ast.Name):
            names.add(decorator.id)
        elif isinstance(decorator, ast.Attribute):
            names.add(decorator.attr)
    return names


def _params(function, drop_first):
    """[[name, default text or None], ...] of a function, `self` left out."""
    args = function.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    result = [[a.arg, None if d is None else ast.unparse(d)] for a, d in zip(positional, defaults)]
    if drop_first and result:
        result = result[1:]
    if args.vararg:
        result.append(["*" + args.vararg.arg, None])
    result += [
        [a.arg, None if d is None else ast.unparse(d)]
        for a, d in zip(args.kwonlyargs, args.kw_defaults)
    ]
    if args.kwarg:
        result.append(["**" + args.kwarg.arg, None])
    return result


def _most_complete(signatures):
    """One signature among the overloads: the longest, the first one on a tie."""
    best = signatures[0]
    for signature in signatures[1:]:
        if len(signature) > len(best):
            best = signature
    return best


def _targets(node):
    """Names assigned by a top-level or class-level assignment."""
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]
    return []


def _is_namedtuple(node):
    return (
        isinstance(node, ast.Assign)
        and isinstance(node.value, ast.Call)
        and getattr(node.value.func, "id", getattr(node.value.func, "attr", None)) == "namedtuple"
    )


def _assignment_kind(node):
    """'namedtuple', 'call' (Name = Class(...)) or 'const' for an assignment."""
    if _is_namedtuple(node):
        return "namedtuple"
    call = getattr(node, "value", None)
    if isinstance(call, ast.Call) and isinstance(call.func, ast.Name):
        return "call"
    return "const"


def _namedtuple_fields(call):
    fields = call.args[1]
    if isinstance(fields, ast.Constant) and isinstance(fields.value, str):
        return fields.value.replace(",", " ").split()
    return [element.value for element in fields.elts]


class Library:
    """The modules of lib/: name -> file, and the resolution of names."""

    def __init__(self, lib=None):
        self.files = {}
        self.roots = []
        folders = sorted(p for p in Path(lib).iterdir() if p.is_dir()) if lib else []
        for folder in folders:
            for source in sorted(folder.glob("*.py")):
                if source.name != "manifest.py":
                    self._add(source.stem, source, root=True)
            for package in sorted(p for p in folder.iterdir() if (p / "__init__.py").is_file()):
                self._add(package.name, package / "__init__.py", root=True)
                for source in sorted(package.glob("*.py")):
                    if source.name != "__init__.py":
                        self._add(f"{package.name}.{source.stem}", source, root=False)

    def _add(self, name, path, root):
        if name in self.files:
            raise ExtractError(f"module {name} found twice: {self.files[name]} and {path}")
        self.files[name] = path
        if root:
            self.roots.append(name)

    def module_of(self, path, node):
        """File of the module an ImportFrom names, or None outside lib/."""
        if node.level:
            # Level 1 only: the package of the file, `__init__.py` or a sibling.
            name = path.parent.name + ("." + node.module if node.module else "")
        else:
            name = node.module
        return self.files.get(name)


def _find(tree, name):
    """Last top-level definition of name: ('class'|'function'|'const'|'import', node)."""
    found = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            found = ("class", node)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            found = ("function", node)
        elif name in _targets(node):
            found = (_assignment_kind(node), node)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if (alias.asname or alias.name) == name:
                    found = ("import", (node, alias.name))
    return found


def _overloads(tree, name):
    """All top-level functions called name (the overloads of a stub)."""
    return [
        n
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name
    ]


class Resolver:
    """Finds what a name stands for, across the imports inside lib/."""

    def __init__(self, library):
        self.library = library
        self.trees = {}

    def tree(self, path):
        if path not in self.trees:
            self.trees[path] = _parse(path)
        return self.trees[path]

    def resolve(self, path, name, _seen=()):
        """(kind, nodes, defining path), or None when name leaves lib/ or is unknown."""
        if (path, name) in _seen:
            return None
        found = _find(self.tree(path), name)
        if found is None:
            return None
        kind, node = found
        if kind == "import":
            statement, original = node
            target = self.library.module_of(path, statement)
            if target is None:
                return None
            return self.resolve(target, original, (*_seen, (path, name)))
        if kind == "function":
            return kind, _overloads(self.tree(path), name), path
        return kind, node, path

    def lazy_table(self, path):
        """name -> module of a lazy table (__getattr__ over a dict), or {}."""
        for node in self.tree(path).body:
            for name in _targets(node):
                if name in LAZY_TABLES and isinstance(node.value, ast.Dict):
                    return ast.literal_eval(node.value)
        return {}

    def exported(self, path):
        """Public names a program can import from the module at path."""
        names = set()
        for node in self.tree(path).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            for target in _targets(node):
                if target == "__all__":
                    names.update(ast.literal_eval(node.value))
                elif target not in LAZY_TABLES:
                    names.add(target)
        names.update(self.lazy_table(path))
        return sorted(n for n in names if _public(n))

    def describe_class(self, node, path):
        """{'init', 'methodes', 'constantes'} of a class, bases flattened."""
        members = {"init": None, "methodes": {}, "constantes": set()}
        for cls_node, _ in self._mro(node, path):
            self._collect(cls_node, members)
        return {
            "init": members["init"] or [],
            "methodes": dict(sorted(members["methodes"].items())),
            "constantes": sorted(members["constantes"]),
        }

    def _mro(self, node, path, _seen=None):
        seen = set() if _seen is None else _seen
        order = [(node, path)]
        seen.add((path, node.name))
        for base in node.bases:
            if not isinstance(base, ast.Name):
                continue
            resolved = self.resolve(path, base.id)
            if resolved is None or resolved[0] != "class":
                continue
            _, base_node, base_path = resolved
            if (base_path, base_node.name) not in seen:
                order += self._mro(base_node, base_path, seen)
        return order

    @staticmethod
    def _collect(node, members):
        """Add what the class node defines and the subclasses (seen first) did not."""
        defined = {"init": [], "methodes": {}}
        constants = set()
        for member in node.body:
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = _decorator_names(member)
                if "property" in decorators or decorators & set(PROPERTY_PARTS):
                    if _public(member.name):
                        constants.add(member.name)
                    continue
                signature = _params(member, drop_first="staticmethod" not in decorators)
                if member.name == "__init__":
                    defined["init"].append(signature)
                elif _public(member.name):
                    defined["methodes"].setdefault(member.name, []).append(signature)
            elif isinstance(member, ast.ClassDef):
                if _public(member.name):  # a class nested in the class: GestureData
                    constants.add(member.name)
            else:
                constants.update(n for n in _targets(member) if _public(n))
        if members["init"] is None and defined["init"]:
            members["init"] = _most_complete(defined["init"])
        for name, signatures in defined["methodes"].items():
            if name not in members["methodes"]:
                members["methodes"][name] = _most_complete(signatures)
        members["constantes"] |= {c for c in constants if c not in members["methodes"]}

    def describe(self, path, name):
        """('classes'|'fonctions'|'constantes', value) for a public name of a module."""
        resolved = self.resolve(path, name)
        if resolved is None:
            table = self.lazy_table(path)
            if name in table:
                files = self.library.files
                target = files.get(f"{path.parent.name}.{table[name]}") or files.get(table[name])
                resolved = self.resolve(target, name) if target else None
        if resolved is None:
            raise ExtractError(f"{path}: cannot find the definition of {name}")
        kind, node, where = resolved
        if kind == "class":
            return "classes", self.describe_class(node, where)
        if kind == "namedtuple":
            fields = _namedtuple_fields(node.value)
            return "classes", {
                "init": [[f, None] for f in fields],
                "methodes": {},
                "constantes": sorted(fields),
            }
        if kind == "function":
            return "fonctions", _most_complete([_params(f, drop_first=False) for f in node])
        if kind == "call":
            # An object made at import time (Steami = _Board()): described by its class.
            made = self.resolve(where, node.value.func.id)
            if made is not None and made[0] == "class":
                return "classes", self.describe_class(made[1], made[2])
        return "constantes", name


def _empty(source):
    return {"source": source, "classes": {}, "fonctions": {}, "constantes": []}


def _module_from_names(resolver, path, names, source):
    module = _empty(source)
    for name in names:
        section, value = resolver.describe(path, name)
        if section == "constantes":
            module["constantes"].append(value)
        else:
            module[section][name] = value
    module["constantes"].sort()
    return module


def _stub_file(stubs, name):
    for candidate in (
        stubs / f"{name}.pyi",
        stubs / "stdlib" / f"{name}.pyi",
        stubs / "stdlib" / name / "__init__.pyi",
    ):
        if candidate.is_file():
            return candidate
    raise ExtractError(f"no stub for {name} in {stubs}")


def _stub_module(stubs, name, keep):
    path = _stub_file(stubs, name)
    tree = _parse(path)
    resolver = Resolver(Library())
    resolver.trees[path] = tree
    names = []
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(node.name)
        else:
            names += _targets(node)
    names = sorted({n for n in names if _public(n)})
    if keep is not None:
        missing = [n for n in keep if n not in names]
        if missing:
            raise ExtractError(f"{path}: no {', '.join(missing)}")
        names = [n for n in names if n in keep]
    return _module_from_names(resolver, path, names, "stubs")


def extraire(dossier_lib, dossier_stubs, version):
    """The description of the public API: dict ready for json.dumps."""
    library = Library(dossier_lib)
    resolver = Resolver(library)
    modules = {}
    for name in sorted(library.roots):
        path = library.files[name]
        modules[name] = _module_from_names(resolver, path, resolver.exported(path), "lib")
    for name, keep in STUB_MODULES.items():
        modules[name] = _stub_module(Path(dossier_stubs), name, keep)
    return {"format": FORMAT, "version": version, "modules": dict(sorted(modules.items()))}


def serialiser(api):
    """The file text: sorted keys, compact, a final newline."""
    return json.dumps(api, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lib", default=Path("lib"), type=Path)
    parser.add_argument("--stubs", default=None, type=Path)
    parser.add_argument("--out", default=None, type=Path)
    parser.add_argument("--version", default="dev")
    args = parser.parse_args(argv)
    out = args.out or Path(".build/api") / f"steami-api-{args.version}.json"

    api = extraire(args.lib, args.stubs or stubs_dir(), args.version)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(serialiser(api), encoding="utf-8")
    counts = {"lib": 0, "stubs": 0}
    for module in api["modules"].values():
        counts[module["source"]] += 1
    print(f"{out}: {counts['lib']} modules from lib, {counts['stubs']} from stubs")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ExtractError as error:
        sys.exit(f"extract_api: {error}")
