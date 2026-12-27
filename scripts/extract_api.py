"""Describe the public API of the library as a JSON file, for the online editor.

The editor python.steami.cc downloads steami-api-<version>.json, attached to
each release, to complete and explain what a program types. Two sources:

- "lib": the sources of lib/. A module is named as a program imports it
  (wsen_hids, not wsen-hids). Its public names are those a program can import
  from it: for a package, the names of its lazy table (_SUBMODULES of steami),
  of its __all__, or, without __all__, what its __init__.py imports from the
  library (re-exports); for a flat module, what it defines, and for jacdac what
  its __getattr__ loads from the jacdac_<name>.py files too (LOADED_BY_NAME).
  A module left without any public name fails the run.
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

Types are optional keys, read from the annotations of lib/, from the table TYPES
of scripts/micropython_api.py for the "micropython" modules, and from
typings/__builtins__.pyi, where the type names are declared. A module, a class
or an instance may have:

    "types": {"<function, method, property or __init__>": {
        "parametres": {"<name, without stars>": <type>, ...},
        "retour": <type>}}

A type is the list of its alternatives: ["ButtonName", "None"]. Each one is the
text of a Python type, one of PYTHON_TYPES below, alone or with its items ("int",
"memoryview", "tuple[int, int, int]"), a class of this file with its module
("steami.Vector", always a dot), or a name of the top-level "types". A reader
ignores a text it does not know:

    "types": {"<Name>": {"valeurs": [["Led.RED", "steami"], ["'CENTER'", null]],
                         "autres": <type>}}

"valeurs" are the texts a program writes, in the order to show them, each with
the module its first name is imported from (null for a literal); "autres" is the
other accepted types, possibly empty. An unknown type is a missing key, never a
partial list: a callback, or a class that no module exports. Constants that
only a submodule has (bq27441.const) are left out of "valeurs".

"sous_modules", next to "modules" and optional, gives the const module of each
package in the form of a module: {"bme280.const": {"source": "lib", ...}}, for
"from bme280.const import OSRS_X2". They are apart because "modules" is what a
program imports by its first name. The const of a package with a lazy table
(steami) is internal: the table lists all that the package exposes. Its optional
"choix" is the part of "constantes" that the types name as values, directly or
through a class (WSEN_HIDS.AVG_2 = AVG_2), in the order of the types: what a
program chooses, the rest being how the driver talks to its chip.

Two optional keys say what exists, for a reader that reports the other names.
They come from scripts/firmware_names.json, read in the firmware itself:

- "python", next to "modules": the names of the module builtins. A program also
  has, without an import, what the compiler gives (const, __debug__, the types of
  viper), __file__, and machine and pyb in main.py after the default boot.py;
- "noms", in the modules of COMPLETE below: all the public names of the module,
  those that are described and those that are not (machine.mem32). Another name
  does not exist on the board. A module without this key may have other names.
"""

import argparse
import ast
import functools
import importlib.util
import json
import re
import sys
from pathlib import Path

FORMAT = 1

# Public attributes set in __init__ that a class means to expose (documented in
# lib/steami_screen/README.md); the others (self.i2c, self.address...) are internals.
EXPOSED_ATTRIBUTES = {"Screen": ("width", "height")}

# The library's own type names, declared in one place that stays off the board.
TYPES_FILE = Path(__file__).resolve().parent.parent / "typings" / "__builtins__.pyi"

PYTHON_TYPES = {
    "bool", "bytearray", "bytes", "complex", "dict", "float", "frozenset",
    "int", "list", "memoryview", "range", "set", "str", "tuple",
}  # fmt: skip

FIRMWARE_NAMES = Path(__file__).resolve().parent / "firmware_names.json"
# The modules whose names are all given: those that students use.
COMPLETE = ("machine", "math", "random", "time")
# MicroPython computes them: they are in no table of the firmware.
COMPUTED = {"sys": {"path", "ps1", "ps2"}}

LAZY_TABLE = "_SUBMODULES"
# Modules whose __getattr__ loads a name from the file <module>_<name in lower case> -> the
# files that hold such a name for the library itself, not for a program.
LOADED_BY_NAME = {"jacdac": ("jacdac_byteport", "jacdac_choose")}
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


def _is_method_with_self(function):
    return "staticmethod" not in _decorator_names(function)


def _annotations(function, drop_first):
    """{"parametres": {name: annotation node}, "retour": node or None} of a function."""
    args = function.args
    positional = args.posonlyargs + args.args
    every = positional[1:] if drop_first else positional
    every = every + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]
    viper = "viper" in _decorator_names(function)

    def kept(note):
        # ptr8 in a viper function is an instruction to the compiler, not a type.
        return note is not None and (not viper or getattr(note, "id", None) in PYTHON_TYPES)

    return {
        "parametres": {a.arg: a.annotation for a in every if kept(a.annotation)},
        "retour": function.returns if kept(function.returns) else None,
    }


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


def _exposed_annotations(class_name, init):
    """{attribute: annotation} of the exposed `self.x: int = ...` of __init__."""
    wanted = EXPOSED_ATTRIBUTES.get(class_name, ())
    return {
        node.target.attr: node.annotation
        for node in ast.walk(init)
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Attribute)
        and node.target.attr in wanted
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


class Types:
    """The type names declared in typings/__builtins__.pyi."""

    def __init__(self, path=TYPES_FILE):
        self.path = path
        self.aliases = {}  # name -> expression
        self.imports = {}  # name -> module it comes from (Pin -> machine)
        self.classes = {}  # name -> class: protocols, and <Name>Fields of a namedtuple
        for node in _parse(path).body if path.is_file() else []:
            if isinstance(node, ast.ImportFrom):
                if node.module not in ("typing", "collections.abc"):
                    self.imports.update({a.asname or a.name: node.module for a in node.names})
            elif isinstance(node, ast.ClassDef):
                self.classes[node.name] = node
            else:
                self.aliases.update(dict.fromkeys(_targets(node), node.value))

    def names(self):
        """Every name an annotation can use."""
        fields = {n for n in self.classes if n.endswith("Fields")}
        return set(self.aliases) | set(self.imports) | (set(self.classes) - fields)

    def fields(self, name):
        """{field: annotation} of the namedtuple called name."""
        node = self.classes.get(f"{name}Fields")
        body = node.body if node else []
        return {m.target.id: m.annotation for m in body if isinstance(m, ast.AnnAssign)}


def _unquoted(node):
    """The expression of an annotation, written in quotes or not."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return ast.parse(node.value, mode="eval").body
    return node


def _union(node):
    """The alternatives of X | Y | Z, in order."""
    node = _unquoted(node)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _union(node.left) + _union(node.right)
    return [node]


def _arguments(node):
    """The items between the brackets of a generic."""
    return node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]


def _generic(node):
    """The name before the brackets (tuple, Literal, Annotated), or None."""
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
        return node.value.id
    return None


class Resolver:
    """Finds what a name stands for, across the imports inside lib/."""

    def __init__(self, library, types=None):
        self.library = library
        self.trees = {}
        self.types = types or Types()
        self.cited = {}  # type name -> its entry in the top-level "types"
        self.chosen = {}  # file -> {constant: None}: those that the cited types name, in order
        self._owners = None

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
        """name -> module of the names that __getattr__ loads, or {}."""
        if path.stem in LOADED_BY_NAME:
            return self.loaded_by_name(path, LOADED_BY_NAME[path.stem])
        for node in self.tree(path).body:
            if LAZY_TABLE in _targets(node) and isinstance(node.value, ast.Dict):
                return ast.literal_eval(node.value)
        return {}

    def loaded_by_name(self, path, internal):
        """name -> module of the class or function that names its file <module>_<name>.py."""
        table = {}
        for file in sorted(path.parent.glob(f"{path.stem}_*.py")):
            if file.stem in internal:
                continue
            for node in self.tree(file).body:
                name = getattr(node, "name", "")  # of a class or a function
                if f"{path.stem}_{name.lower()}" == file.stem:
                    table[name] = file.stem
        return table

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
                elif target != LAZY_TABLE:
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
        members["types"] = {}
        for cls_node, cls_path in self._mro(node, path):
            self._collect(cls_node, members)
            self._collect_types(cls_node, cls_path, members)
        shown = {"__init__", *members["methodes"], *members["proprietes"]}
        types = {n: t for n, t in members["types"].items() if n in shown and t}
        return {
            "init": members["init"] or [],
            "methodes": dict(sorted(members["methodes"].items())),
            "proprietes": sorted(members["proprietes"]),
            "constantes": sorted(members["constantes"]),
            **({"types": types} if types else {}),
        }

    def owners(self):
        """(file, class) -> the modules a program can import this class from."""
        if self._owners is None:
            self._owners = {}
            for module in sorted(self.library.roots):
                path = self.library.files[module]
                for name in self.exported(path):
                    kind, node, where = self.definition(path, name)
                    if kind == "class":
                        self._owners.setdefault((where, node.name), []).append((module, name))
                    elif kind == "namedtuple":
                        self._owners.setdefault((where, name), []).append((module, name))
        return self._owners

    def _class_text(self, path, name):
        """ "steami.Vector" for a class name used in the file at path, or None.

        None: a class that no module exports, or that is not in lib/. Raises
        when the name means nothing.
        """
        resolved = self.resolve(path, name)
        if resolved is None and name in self.types.imports:
            module = self.types.imports[name]
            if module not in self.library.files:
                table = _table().MODULES.get(module, {})
                return f"{module}.{name}" if name in table.get("classes", {}) else None
            path = self.library.files[module]
            resolved = self.resolve(path, name)
        if resolved is None:
            if name in self.types.classes or name == "object":
                return None
            raise ExtractError(f"{path}: the type {name} is declared nowhere")
        kind, node, where = resolved
        known = self.owners().get((where, node.name if kind == "class" else name), [])
        if not known:
            return None
        # The package of the file first, when several modules export the class.
        own = [o for o in known if o[0] in (path.parent.name, path.stem)]
        return ".".join((own or known)[0])

    def type_texts(self, path, annotation):
        """The alternatives of an annotation of the file at path, or None when unknown."""
        texts = []
        for node in _union(annotation):
            text = self._type_text(path, node)
            if text is None:
                return None
            if text not in texts:
                texts.append(text)
        return texts

    def _type_text(self, path, node):
        if isinstance(node, ast.Constant) and node.value is None:
            return "None"
        if isinstance(node, ast.Name):
            if node.id in PYTHON_TYPES:
                return node.id
            if node.id in self.types.aliases and (
                path == self.types.path or self.resolve(path, node.id) is None
            ):
                return node.id if self._cite(node.id) else None
            return self._class_text(path, node.id)
        if _generic(node) in self.types.imports:
            return self._type_text(path, node.value)  # array[int]
        if _generic(node) in PYTHON_TYPES:
            items = []
            for item in _arguments(node):
                if isinstance(item, ast.Constant) and item.value is Ellipsis:
                    items.append("...")
                    continue
                inner = self.type_texts(path, item)
                if inner is None or len(inner) > 1:
                    return node.value.id  # a union inside: the container alone is true
                items += inner
            return f"{node.value.id}[{', '.join(items)}]"
        raise ExtractError(f"{path}: cannot describe the type {ast.unparse(node)}")

    def _cite(self, name):
        """Describe the declared type name once; False when there is nothing to say."""
        if name not in self.cited:
            self.cited[name] = None  # a type that contains itself would never end
            self.cited[name] = self._describe_type(name)
        return self.cited[name] is not None

    def _describe_type(self, name):
        """{"valeurs", "autres"} of a declared type name, or None (a callback)."""
        values = []
        others = []
        for part in _union(self.types.aliases[name]):
            node, *named = _arguments(part) if _generic(part) == "Annotated" else [part]
            literals = []
            for item in _union(node):
                if _generic(item) == "Literal":
                    literals += [ast.literal_eval(a) for a in _arguments(item)]
                    continue
                text = None
                if _generic(item) in {None, *PYTHON_TYPES, *self.types.imports}:
                    text = self._type_text(self.types.path, item)
                if text is None:
                    return None
                others.append(text)
            if named:
                shown = self._named_values(name, [n.value for n in named], literals)
            else:
                shown = [[repr(v), None] for v in literals]
            if not shown:  # constants of a submodule only: their Python type
                others += sorted({type(v).__name__ for v in literals})
            values += shown
        return {"valeurs": values, "autres": list(dict.fromkeys(others))}

    def _named_values(self, type_name, dotted_names, literals):
        """[[text, module], ...] of the names of a type; checks each name and its value."""
        values = []
        found = []
        for dotted in dotted_names:
            module, rest = self._split(type_name, dotted)
            if module not in self.library.files:
                self._check_micropython_constant(type_name, dotted, module, rest)
                values.append([".".join(rest), module])
                continue
            path = self.library.files[module]
            first = rest[0]
            found.append(self._constant(type_name, dotted, path, rest))
            if module in self.library.roots and first in self.exported(path):
                values.append([".".join(rest), module])
        if literals and (len(found) != len(literals) or any(v not in found for v in literals)):
            raise ExtractError(f"type {type_name}: the values {literals} are not {found}")
        return values

    @staticmethod
    def _check_micropython_constant(type_name, dotted, module, names):
        """Raise when the table has no constant NAME or Class.NAME; it gives no value."""
        place = _table().MODULES[module]
        for name in names[:-1]:
            place = place.get("classes", {}).get(name, {})
        if names[-1] not in place.get("constantes", ()):
            raise ExtractError(f"type {type_name}: {dotted} is not a constant")

    def _constant(self, type_name, dotted, path, names):
        """The value of NAME or Class.NAME: (255, 0, 0), const(2), or another constant."""
        kind, node, where = self.definition(path, names[0])
        if kind == "class" and len(names) == 2:
            node = next((n for n in node.body if names[1] in _targets(n)), None)
        elif len(names) != 1:
            node = None
        value = getattr(node, "value", None)
        if value is None:
            raise ExtractError(f"type {type_name}: {dotted} is not a constant")
        if len(names) == 1:
            self.chosen.setdefault(where, {})[names[0]] = None
        if isinstance(value, ast.Call) and getattr(value.func, "id", None) == "const":
            value = value.args[0]
        if isinstance(value, (ast.Name, ast.Attribute)):
            return self._constant(type_name, dotted, where, ast.unparse(value).split("."))
        return ast.literal_eval(value)

    def _split(self, type_name, dotted):
        """(module, [names]): the longest module that starts the dotted name."""
        parts = dotted.split(".")
        for end in range(len(parts) - 1, 0, -1):
            module = ".".join(parts[:end])
            if module in self.library.files or module in _table().MODULES:
                return module, parts[end:]
        raise ExtractError(f"type {type_name}: {dotted} is in no module")

    def function_types(self, path, annotations):
        """The "types" entry of one function, {} when nothing is known."""
        params = {
            name: texts
            for name, node in annotations["parametres"].items()
            if (texts := self.type_texts(path, node))
        }
        entry = {"parametres": params} if params else {}
        if annotations["retour"] is not None:
            result = self.type_texts(path, annotations["retour"])
            if result:
                entry["retour"] = result
        return entry

    def types_of_function(self, path, name):
        """The "types" entry of a public function of a module."""
        _, nodes, where = self.definition(path, name)
        entries = [self.function_types(where, _annotations(n, drop_first=False)) for n in nodes]
        return max(entries, key=lambda e: len(e.get("parametres", {})))

    def _collect_types(self, node, path, members):
        """Add the types of what the class node defines and the subclasses did not."""
        found = {}
        for member in node.body:
            if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if _decorator_names(member) & {"setter", "deleter"}:
                    continue
                if not _public(member.name) and member.name != "__init__":
                    continue
                notes = _annotations(member, drop_first=_is_method_with_self(member))
                if member.name == "__init__":
                    notes["retour"] = None
                    for name, note in _exposed_annotations(node.name, member).items():
                        found[name] = self.function_types(path, {"parametres": {}, "retour": note})
                found[member.name] = self.function_types(path, notes)
            else:
                value = getattr(member, "value", None)
                if isinstance(value, ast.Name) and value.id in found:
                    found.update(dict.fromkeys(_targets(member), found[value.id]))
        for name, entry in found.items():
            members["types"].setdefault(name, entry)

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

    def definition(self, path, name):
        """(kind, nodes, defining path) of a public name of a module, lazy table included."""
        resolved = self.resolve(path, name)
        if resolved is None:
            table = self.lazy_table(path)
            if name in table:
                files = self.library.files
                target = files.get(f"{path.parent.name}.{table[name]}") or files.get(table[name])
                resolved = self.resolve(target, name) if target else None
        if resolved is None:
            raise ExtractError(f"{path}: cannot find the definition of {name}")
        return resolved

    def describe(self, path, name):
        """('classes'|'fonctions'|'constantes', value) for a public name of a module."""
        kind, node, where = self.definition(path, name)
        if kind == "class":
            return "classes", self.describe_class(node, where)
        if kind == "namedtuple":
            fields = _namedtuple_fields(node.value)
            notes = self.types.fields(name)
            if notes and list(notes) != fields:
                raise ExtractError(f"type {name}Fields: {list(notes)} are not {fields}")
            known = self.function_types(where, {"parametres": notes, "retour": None})
            params = known.get("parametres", {})
            types = {n: {"retour": t} for n, t in params.items()}
            if params:
                types["__init__"] = known
            return "classes", {
                "init": [[f, None] for f in fields],
                "methodes": {},
                "proprietes": sorted(fields),
                "constantes": [],
                **({"types": types} if types else {}),
            }
        if kind == "function":
            return "fonctions", _most_complete([_params(f, drop_first=False) for f in node])
        if kind == "call":
            # An object made at import time (Steami = _Board()): described by its class.
            made = self.resolve(where, node.value.func.id)
            if made is not None and made[0] == "class":
                instance = self.describe_class(made[1], made[2])
                del instance["init"]
                instance.get("types", {}).pop("__init__", None)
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
    types = {name: resolver.types_of_function(path, name) for name in module["fonctions"]}
    if any(types.values()):
        module["types"] = {name: entry for name, entry in types.items() if entry}
    module["constantes"].sort()
    return module


@functools.cache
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


def _micropython_types(resolver, where, signatures, texts):
    """The "types" of the functions of a module or class of the table.

    signatures: {name: signature}; texts: {name: "a: int -> int"}, with the same
    names and the same parameters.
    """
    if set(signatures) != set(texts):
        raise ExtractError(f"{where}: types of {sorted(set(signatures) ^ set(texts))}?")
    types = {}
    for name, text in texts.items():
        params, arrow, result = (part.strip() for part in text.partition("->"))
        if bool(arrow) == (name == "__init__"):
            raise ExtractError(f"{where}.{name}: a result is for each function but __init__")
        node = ast.parse(f"def f({params}){arrow}{result or ''}: ...").body[0]
        notes = _annotations(node, drop_first=False)
        wanted = [p[0].lstrip("*") for p in signatures[name]]
        if list(notes["parametres"]) != wanted:
            raise ExtractError(
                f"{where}.{name}: types of {list(notes['parametres'])}, not {wanted}"
            )
        entry = resolver.function_types(resolver.types.path, notes)
        if entry:
            types[name] = entry
    return {"types": types} if types else {}


def _micropython_module(resolver, name, table, texts):
    """A module of the table MODULES, with its texts of the table TYPES."""
    module = _empty("micropython")
    module["fonctions"] = {n: signature(t) for n, t in table.get("fonctions", {}).items()}
    module["constantes"] = sorted(table.get("constantes", ()))
    module.update(_micropython_types(resolver, name, module["fonctions"], texts["fonctions"]))
    for cls, content in table.get("classes", {}).items():
        init = signature(content["init"])
        methods = {n: signature(t) for n, t in sorted(content["methodes"].items())}
        signatures = {"__init__": init, **methods}
        module["classes"][cls] = {
            "init": init,
            "methodes": methods,
            "proprietes": [],
            "constantes": sorted(content["constantes"]),
            **_micropython_types(resolver, f"{name}.{cls}", signatures, texts["classes"][cls]),
        }
    return module


def _firmware_names():
    """The content of scripts/firmware_names.json."""
    return json.loads(FIRMWARE_NAMES.read_text(encoding="utf-8"))


def check_names(modules, names):
    """Fail when a "micropython" module describes a name that the firmware does not have."""
    missing = []
    for name, module in modules.items():
        if module["source"] != "micropython":
            continue
        if name not in names["modules"]:
            missing.append(name)
            continue
        there = {*names["modules"][name], *COMPUTED.get(name, ())}
        described = {*module["classes"], *module["fonctions"], *module["constantes"]}
        missing += [f"{name}.{n}" for n in sorted(described - there)]
    if missing:
        raise ExtractError(f"not in the firmware: {', '.join(missing)}")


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


def _const_submodules(resolver):
    """{"bme280.const": module} of the packages whose const a program may import.

    Call it once the modules are described: their types tell the choices.
    """
    files = resolver.library.files
    found = {}
    for name in sorted(files):
        package, _, last = name.partition(".")
        if last != "const" or resolver.lazy_table(files[package]):
            continue
        names = resolver.exported(files[name])
        if names:
            found[name] = _module_from_names(resolver, files[name], names, "lib")
            choices = [n for n in resolver.chosen.get(files[name], ()) if n in names]
            if choices:
                found[name]["choix"] = choices
    return found


def extraire(dossier_lib, version, types=TYPES_FILE):
    """The description of the public API: dict ready for json.dumps."""
    library = Library(dossier_lib)
    resolver = Resolver(library, Types(types))
    modules = {}
    for name in sorted(library.roots):
        path = library.files[name]
        names = resolver.exported(path)
        if not names:
            raise ExtractError(f"{path}: module {name} has no public name")
        modules[name] = _module_from_names(resolver, path, names, "lib")
    submodules = _const_submodules(resolver)
    # The table always goes with the declared names of this repository.
    tabled = resolver if types == TYPES_FILE else Resolver(library, Types())
    for name, content in _table().MODULES.items():
        modules[name] = _micropython_module(tabled, name, content, _table().TYPES[name])
    names = _firmware_names()
    check_names(modules, names)
    for name in COMPLETE:
        modules[name]["noms"] = names["modules"][name]
    api = {"format": FORMAT, "version": version, "modules": dict(sorted(modules.items()))}
    api["python"] = names["python"]
    if submodules:
        api["sous_modules"] = submodules
    cited = {
        name: entry for name, entry in sorted({**tabled.cited, **resolver.cited}.items()) if entry
    }
    if cited:
        api["types"] = cited
    return api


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
