"""Describe the public API of the library as a JSON file, for the online editor.

The editor python.steami.cc downloads steami-api-<version>.json, attached to
each release, to complete and explain what a program types. Two sources:

- "lib": the sources of lib/. A module is named as a program imports it
  (wsen_hids, not wsen-hids). Its public names are those a program can import
  from it: for a package, the names of its lazy table (_SUBMODULES of steami,
  _MODULES of jacdac), of its __all__, or, without __all__, what its
  __init__.py imports from the library (re-exports); for a flat module, what
  it defines. A module left without any public name fails the run.
- "micropython": time, random, math, gc, struct, sys and machine, from the
  table written by hand in scripts/micropython_api.py (checked against the C
  sources of the firmware, which that file explains). No stubs are read.

Nothing is imported: the sources are only parsed, so no board is needed and
the standard library is enough. A name that cannot be found fails the run
instead of being left out.

Usage: python3 scripts/extract_api.py [--lib lib]
           [--out .build/api/steami-api-dev.json] [--version dev]
       python3 scripts/extract_api.py --check-fork .build/micropython-steami
           (fails when the fork's MicroPython is not the version of the table)

Format (version 1). Every key below is always present, possibly empty:

    {"format": 1, "version": "vX.Y.Z", "modules": {"<module>": {
       "source": "lib" | "micropython",
       "classes": {"<Class>": {
           "init": [<parameter>, ...],              # constructor, self left out
           "methodes": {"<name>": [<parameter>, ...]},  # inherited ones included
           "proprietes": ["<name>", ...],           # properties, exposed attributes
           "constantes": ["<NAME>", ...]}},         # class constants (Led.RED)
       "fonctions": {"<name>": [<parameter>, ...]},
       "constantes": ["<NAME>", ...],               # module-level names (PAD_P24)
       "instances": {"<Name>": {                    # object made at import time
           "methodes": {...}, "proprietes": [...], "constantes": [...]}}}}}

A parameter is [name, default or null], or [name, default or null, true] when it
is keyword-only (after "*": Timer(-1, Timer.PERIODIC) raises, mode= is needed);
a required keyword-only parameter may follow an optional one. Null means no
default, a text is the default as ast.unparse writes it ("'CENTER'", "0"). "*args" and "**kwargs" keep
their stars; the bare "/" and "*" markers are never listed. A default that is
the text "..." is an UNKNOWN default: the parameter is optional but has no
meaningful default value (absent, or "keep the current value"). For the
"micropython" modules, null means the C code requires the argument, and no
required positional parameter follows an optional one.
"""

import argparse
import ast
import importlib.util
import json
import re
import sys
from pathlib import Path

FORMAT = 1

# Public attributes set in __init__ that a class means to expose (documented in
# lib/steami_screen/README.md); the others (self.i2c, self.address...) are internals.
EXPOSED_ATTRIBUTES = {"Screen": ("width", "height")}

LAZY_TABLES = ("_SUBMODULES", "_MODULES")
PROPERTY_PARTS = ("setter", "getter", "deleter")


class ExtractError(Exception):
    """A name of the API cannot be described: the file would be wrong."""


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
    """[[name, default text or None], ...] of a function, `self` left out.

    A keyword-only parameter (after `*` or `*args`) has a third item, True.
    """
    args = function.args
    positional = args.posonlyargs + args.args
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    result = [[a.arg, None if d is None else ast.unparse(d)] for a, d in zip(positional, defaults)]
    if drop_first and result:
        result = result[1:]
    if args.vararg:
        result.append(["*" + args.vararg.arg, None])
    result += [
        [a.arg, None if d is None else ast.unparse(d), True]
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


def _exposed_attributes(class_name, init):
    """Attributes `self.x = ...` of __init__ that the class means to expose."""
    wanted = EXPOSED_ATTRIBUTES.get(class_name, ())
    return {
        target.attr
        for node in ast.walk(init)
        if isinstance(node, (ast.Assign, ast.AnnAssign))
        for target in (node.targets if isinstance(node, ast.Assign) else [node.target])
        if isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Name)
        and target.value.id == "self"
        and target.attr in wanted
    }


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
        has_all = False
        for node in self.tree(path).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
            for target in _targets(node):
                if target == "__all__":
                    has_all = True
                    names.update(ast.literal_eval(node.value))
                elif target not in LAZY_TABLES:
                    names.add(target)
        names.update(self.lazy_table(path))
        if path.name == "__init__.py" and not has_all and not self.lazy_table(path):
            # No __all__, no lazy table: `from x import Name` re-exports Name.
            for node in self.tree(path).body:
                if isinstance(node, ast.ImportFrom) and self.library.module_of(path, node):
                    names.update(a.asname or a.name for a in node.names if a.name != "*")
        return sorted(n for n in names if _public(n))

    def describe_class(self, node, path):
        """{'init', 'methodes', 'proprietes', 'constantes'} of a class, bases flattened."""
        members = {"init": None, "methodes": {}, "proprietes": set(), "constantes": set()}
        for cls_node, _ in self._mro(node, path):
            self._collect(cls_node, members)
        return {
            "init": members["init"] or [],
            "methodes": dict(sorted(members["methodes"].items())),
            "proprietes": sorted(members["proprietes"]),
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
        properties = set()
        local_methods = {
            m.name
            for m in node.body
            if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)) and not _decorator_names(m)
        }
        for member in node.body:
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                decorators = _decorator_names(member)
                if "property" in decorators or decorators & set(PROPERTY_PARTS):
                    if _public(member.name):
                        properties.add(member.name)
                    continue
                signature = _params(member, drop_first="staticmethod" not in decorators)
                if member.name == "__init__":
                    defined["init"].append(signature)
                    properties.update(_exposed_attributes(node.name, member))
                elif _public(member.name):
                    defined["methodes"].setdefault(member.name, []).append(signature)
            elif isinstance(member, ast.ClassDef):
                if _public(member.name):  # a class nested in the class: GestureData
                    constants.add(member.name)
            else:
                for name in _targets(member):
                    value = getattr(member, "value", None)
                    if isinstance(value, ast.Name) and value.id in local_methods:
                        # interrupt_on_raising = interrupt_on_rising: a method, same parameters
                        if _public(name):
                            defined["methodes"].setdefault(name, []).extend(
                                defined["methodes"].get(value.id) or []
                            )
                    elif _public(name):
                        constants.add(name)
        if members["init"] is None and defined["init"]:
            members["init"] = _most_complete(defined["init"])
        for name, signatures in defined["methodes"].items():
            if name not in members["methodes"]:
                members["methodes"][name] = _most_complete(signatures)
        taken = set(members["methodes"])
        members["proprietes"] |= {p for p in properties if p not in taken}
        members["constantes"] |= {c for c in constants if c not in taken | properties}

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
                "proprietes": sorted(fields),
                "constantes": [],
            }
        if kind == "function":
            return "fonctions", _most_complete([_params(f, drop_first=False) for f in node])
        if kind == "call":
            # An object made at import time (Steami = _Board()): described by its class.
            made = self.resolve(where, node.value.func.id)
            if made is not None and made[0] == "class":
                instance = self.describe_class(made[1], made[2])
                del instance["init"]
                return "instances", instance
        return "constantes", name


def _empty(source):
    return {
        "source": source,
        "classes": {},
        "fonctions": {},
        "constantes": [],
        "instances": {},
    }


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


def _table():
    """scripts/micropython_api.py, loaded from beside this file."""
    path = Path(__file__).resolve().parent / "micropython_api.py"
    spec = importlib.util.spec_from_file_location("micropython_api", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def signature(text):
    """[[name, default or None], ...] from the text of a parameter list.

    A bare "*" in the text starts the keyword-only parameters, which get a third item, True.
    """
    result = []
    keyword_only = False
    for part in text.split(", ") if text else []:
        if part == "*":
            keyword_only = True
            continue
        name, equal, default = part.partition("=")
        item = [name, default if equal else None]
        if keyword_only:
            item.append(True)
        result.append(item)
    return result


def _micropython_module(table):
    module = _empty("micropython")
    module["fonctions"] = {n: signature(t) for n, t in table.get("fonctions", {}).items()}
    module["constantes"] = sorted(table.get("constantes", ()))
    for name, content in table.get("classes", {}).items():
        module["classes"][name] = {
            "init": signature(content["init"]),
            "methodes": {n: signature(t) for n, t in sorted(content["methodes"].items())},
            "proprietes": [],
            "constantes": sorted(content["constantes"]),
        }
    return module


def problems_of_signatures(modules):
    """Texts naming each parameter list where a positional parameter is required after an optional one.

    A required keyword-only parameter may follow an optional one: it is never positional.
    """
    problems = []
    for name, info in modules.items():
        lists = {f"{name}.{n}": p for n, p in info["fonctions"].items()}
        for cls, content in info["classes"].items():
            lists[f"{name}.{cls}"] = content["init"]
            lists.update({f"{name}.{cls}.{n}": p for n, p in content["methodes"].items()})
        for where, params in lists.items():
            optional = False
            for param in params:
                if len(param) == 3:  # keyword-only: no order to respect
                    continue
                if param[1] is not None or param[0].startswith("*"):
                    optional = True
                elif optional:
                    problems.append(f"{where}: {param[0]} is required after an optional parameter")
    return problems


def extraire(dossier_lib, version):
    """The description of the public API: dict ready for json.dumps."""
    library = Library(dossier_lib)
    resolver = Resolver(library)
    modules = {}
    for name in sorted(library.roots):
        path = library.files[name]
        names = resolver.exported(path)
        if not names:
            raise ExtractError(f"{path}: module {name} has no public name")
        modules[name] = _module_from_names(resolver, path, names, "lib")
    for name, content in _table().MODULES.items():
        modules[name] = _micropython_module(content)
    return {"format": FORMAT, "version": version, "modules": dict(sorted(modules.items()))}


def serialiser(api):
    """The file text: sorted keys, compact, a final newline."""
    return json.dumps(api, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"


def fork_version(fork):
    """'vMAJOR.MINOR.MICRO' of the MicroPython sources in the folder `fork`."""
    text = (Path(fork) / "py" / "mpconfig.h").read_text(encoding="utf-8")
    parts = [
        re.search(rf"#define MICROPY_VERSION_{k}\s+(\d+)", text)
        for k in ("MAJOR", "MINOR", "MICRO")
    ]
    if not all(parts):
        raise ExtractError(f"{fork}: no MICROPY_VERSION_* in py/mpconfig.h")
    return "v" + ".".join(m.group(1) for m in parts)


def check_fork(fork):
    """Fail when the firmware's MicroPython is not the one of micropython_api.py."""
    found = fork_version(fork)
    wanted = _table().VERSION
    if found != wanted:
        raise ExtractError(
            f"the firmware is MicroPython {found} but scripts/micropython_api.py describes "
            f"{wanted}: check each name and signature of that file against the C sources "
            f"of {found}, then change VERSION"
        )
    print(f"MicroPython {found}: scripts/micropython_api.py is for this version.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lib", default=Path("lib"), type=Path)
    parser.add_argument("--out", default=None, type=Path)
    parser.add_argument("--version", default="dev")
    parser.add_argument("--check-fork", default=None, type=Path, metavar="DIR")
    args = parser.parse_args(argv)
    if args.check_fork:
        check_fork(args.check_fork)
        return 0
    out = args.out or Path(".build/api") / f"steami-api-{args.version}.json"

    api = extraire(args.lib, args.version)
    problems = problems_of_signatures(api["modules"])
    if problems:
        raise ExtractError("; ".join(problems))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(serialiser(api), encoding="utf-8")
    counts = {"lib": 0, "micropython": 0}
    for module in api["modules"].values():
        counts[module["source"]] += 1
    print(f"{out}: {counts['lib']} modules from lib, {counts['micropython']} from MicroPython")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ExtractError as error:
        sys.exit(f"extract_api: {error}")
