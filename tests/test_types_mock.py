"""Mock tests of the type annotations of lib/.

The API file of each release takes its types from them (scripts/extract_api.py),
for the completion of the online editor. A function without types, or a list of
values that the code no longer has, is a wrong or missing suggestion there.
"""

import ast
import builtins
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
LIB = ROOT / "lib"
SOURCES = sorted(
    p for p in LIB.rglob("*.py") if "examples" not in p.parts and p.name != "manifest.py"
)

_spec = importlib.util.spec_from_file_location("extract_api", ROOT / "scripts" / "extract_api.py")
extract_api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extract_api)


def _functions(body, in_class=False):
    """(function, is a method) for each function of a file, methods included, nested ones not."""
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node, in_class
        elif isinstance(node, ast.ClassDef):
            yield from _functions(node.body, True)
        elif isinstance(node, (ast.If, ast.Try)):
            for part in ("body", "orelse", "finalbody"):
                yield from _functions(getattr(node, part, []), in_class)
            for handler in getattr(node, "handlers", []):
                yield from _functions(handler.body, in_class)


def _is_public(name):
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _is_viper(function):
    return "viper" in extract_api._decorator_names(function)


def missing_types(source):
    """["line: name: what is missing", ...] for the public functions of a source text."""
    problems = []
    for function, in_class in _functions(ast.parse(source).body):
        if not _is_public(function.name) or _is_viper(function):
            continue
        args = function.args
        every = args.posonlyargs + args.args
        if in_class and "staticmethod" not in extract_api._decorator_names(function):
            every = every[1:]
        every = every + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]
        missing = [a.arg for a in every if a.annotation is None]
        if function.returns is None:
            missing.append("the result (->)")
        if missing:
            problems.append(
                f"{function.lineno}: {function.name}: no type for {', '.join(missing)}"
            )
    return problems


def unsafe_types(source):
    """Annotations that CPython evaluates although they name something else than a builtin."""
    problems = []
    for function, _ in _functions(ast.parse(source).body):
        if _is_viper(function):
            continue
        args = function.args
        every = args.posonlyargs + args.args + args.kwonlyargs
        every += [a for a in (args.vararg, args.kwarg) if a]
        for note in [a.annotation for a in every] + [function.returns]:
            names = [n.id for n in ast.walk(note) if isinstance(n, ast.Name)] if note else []
            problems += [
                f"{function.lineno}: {function.name}: write {ast.unparse(note)} in quotes"
                for name in names
                if not hasattr(builtins, name)
            ]
    return problems


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(LIB)))
def test_every_public_function_has_types_mock(path):
    """Types on each parameter and on the result; see "Type annotations" in CONTRIBUTING.md."""
    assert missing_types(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: str(p.relative_to(LIB)))
def test_annotations_are_safe_mock(path):
    """The names of the library are in quotes, and nothing of typing goes on the board."""
    source = path.read_text(encoding="utf-8")
    assert unsafe_types(source) == []
    assert not re.search(r"^\s*(from|import) typing\b", source, re.MULTILINE)


def test_the_rule_sees_what_is_missing_mock():
    source = """
def ok(a: int, *rest: int) -> None: ...
def _private(a): ...
def bad(a, *, b=0): ...
class _Board(object):
    def __init__(self): ...
    def get(self, a: int): ...
    @staticmethod
    def make(a) -> int: ...
    @micropython.viper
    def fast(p): ...
"""
    assert missing_types(source) == [
        "4: bad: no type for a, b, the result (->)",
        "6: __init__: no type for the result (->)",
        "7: get: no type for the result (->)",
        "9: make: no type for a",
    ]
    assert unsafe_types('def f(a: Led, b: "Led", c: int | None) -> None: ...') == [
        "1: f: write Led in quotes"
    ]


def test_ruff_knows_the_declared_names_mock():
    """`builtins` of ruff and typings/__builtins__.pyi: the same names."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    listed = re.search(r"^builtins = \[(.*?)^\]", text, re.MULTILINE | re.DOTALL).group(1)
    assert re.findall(r'"(\w+)"', listed) == sorted(extract_api.Types().names())


def test_no_class_is_used_without_its_import_mock():
    """ruff takes the declared names for builtins: a forgotten import is for this test to see."""
    declared = extract_api.Types().names()
    problems = []
    for path in sorted([*LIB.rglob("*.py"), *(ROOT / "tests").rglob("*.py")]):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and _is_store(n)}
        bound |= {a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)}
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                bound |= {a.asname or a.name for a in node.names}
            elif isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                bound.add(node.name)
        problems += [
            f"{path.relative_to(ROOT)}:{n.lineno}: {n.id} is not imported"
            for n in ast.walk(tree)
            if isinstance(n, ast.Name) and n.id in declared - bound
        ]
    assert problems == []


def _is_store(name):
    return isinstance(name.ctx, ast.Store)


def _declared_values(name):
    """The values of the Literals of a declared type name."""
    return {
        ast.literal_eval(item)
        for node in ast.walk(extract_api.Types().aliases[name])
        if extract_api._generic(node) == "Literal"
        for item in extract_api._arguments(node)
    }


def _tree(path):
    return ast.parse((LIB / path).read_text(encoding="utf-8"))


def _constant_of(path, name):
    """The value of a module constant; the keys of a dict."""
    for node in _tree(path).body:
        if name in extract_api._targets(node):
            if isinstance(node.value, ast.Dict):
                return {ast.literal_eval(k) for k in node.value.keys}
            return set(ast.literal_eval(node.value))
    raise AssertionError(f"{path}: no {name}")


def _body_of(path, *functions):
    """The nodes of the functions called so, without their docstrings."""
    found = [f for f, _ in _functions(_tree(path).body) if f.name in functions]
    assert len(found) == len(functions), (path, functions)
    for function in found:
        body = function.body[1:] if ast.get_docstring(function) else function.body
        for statement in body:
            yield from ast.walk(statement)


def _returned_texts(path, function):
    """The texts that a function returns, alone or first in a tuple."""
    for node in _body_of(path, function):
        if isinstance(node, ast.Return):
            value = node.value.elts[0] if isinstance(node.value, ast.Tuple) else node.value
            yield ast.literal_eval(value)


def _places():
    """The texts that Screen compares `at` with; "CENTER" is what is left, its default."""
    for node in _body_of("steami_screen/steami_screen/device.py", "_at", "text"):
        if isinstance(node, ast.Compare) and getattr(node.left, "id", None) == "at":
            for right in node.comparators:
                yield from (
                    ast.literal_eval(right)
                    if isinstance(right, ast.Tuple)
                    else [ast.literal_eval(right)]
                )


def _list_in(path, function):
    """The only list of texts written in a function."""
    (node,) = [n for n in _body_of(path, function) if isinstance(n, ast.List)]
    return set(ast.literal_eval(node))


def _dict_keys_in(path, function):
    (node,) = [n for n in _body_of(path, function) if isinstance(n, ast.Dict)]
    return {ast.literal_eval(k) for k in node.keys}


LIS2MDL = "lis2mdl/lis2mdl/device.py"
ISM330DL = "ism330dl/ism330dl/device.py"
VL53L1X = "vl53l1x/vl53l1x/device.py"

# Declared type, values it adds to those of the code, values of the code.
CLOSED_LISTS = [
    ("Face", set(), lambda: _constant_of("steami_screen/steami_screen/const.py", "FACES")),
    ("Position", {"CENTER"}, lambda: set(_places())),
    ("CardinalPosition", {"CENTER"}, lambda: set(_places())),
    ("ButtonName", set(), lambda: _constant_of("steami/steami/buttons.py", "_NAMES")),
    ("GestureName", set(), lambda: _constant_of("steami/steami/gesture.py", "_DIRECTIONS")),
    ("CompassDirection", {""}, lambda: _list_in(LIS2MDL, "direction_label")),
    ("Lis2mdlDirection", set(), lambda: _list_in(LIS2MDL, "direction_label")),
    ("Lis2mdlMode", set(), lambda: _dict_keys_in(LIS2MDL, "set_mode")),
    ("Lis2mdlPowerOnMode", set(), lambda: _dict_keys_in(LIS2MDL, "power_on")),
    ("Lis2mdlOdr", set(), lambda: _dict_keys_in(LIS2MDL, "set_odr")),
    ("BoardOrientation", {""}, lambda: set(_returned_texts(ISM330DL, "orientation"))),
    ("Ism330dlOrientation", set(), lambda: set(_returned_texts(ISM330DL, "orientation"))),
    ("Ism330dlMotion", set(), lambda: set(_returned_texts(ISM330DL, "motion"))),
    (
        "SteamiConfigSensor",
        set(),
        lambda: _constant_of("steami_config/steami_config/device.py", "_SENSOR_KEYS"),
    ),
    ("Vl53l1xMode", set(), lambda: _dict_keys_in(VL53L1X, "set_continuous")),
    ("Vl53l1xBudget", set(), lambda: _constant_of(VL53L1X, "_BUDGETS_MS")),
    # The radio answers for its own chip, which is not in Chip.
    ("ChipInUse", {"STM32WB55", ""}, lambda: _declared_values("ChipName")),
]


@pytest.mark.parametrize(("name", "added", "code"), CLOSED_LISTS, ids=[c[0] for c in CLOSED_LISTS])
def test_closed_lists_are_those_of_the_code_mock(name, added, code):
    """A value added to the code or to the type alone is a wrong suggestion in the editor."""
    assert _declared_values(name) == code() | added


@pytest.mark.parametrize(
    ("name", "module", "cls"),
    [
        ("LedColor", "steami", "Led"),
        ("GestureName", "steami", "Gesture"),
        ("ReleaseName", "steami", "Release"),
        ("ChipName", "steami", "Chip"),
        ("FunctionName", "steami", "Function"),
        ("StatusName", "steami", "Status"),
        ("OriginName", "steami", "Origin"),
    ],
)
def test_types_have_every_constant_of_their_class_mock(api, name, module, cls):
    constants = api["modules"][module]["classes"][cls]["constantes"]
    assert sorted(v[0] for v in api["types"][name]["valeurs"]) == [f"{cls}.{c}" for c in constants]


def test_colours_and_pads_are_all_there_mock(api):
    shown = {name: {v[0] for v in api["types"][name]["valeurs"]} for name in api["types"]}
    modules = api["modules"]
    assert shown["ScreenColor"] == set(modules["steami_screen"]["constantes"]) - {"FACES"}
    pads = {c for c in modules["steami"]["constantes"] if c.startswith("PAD_")}
    assert shown["PadNumber"] == pads


@pytest.fixture(scope="module")
def api():
    return extract_api.extraire(LIB, "v9.9.9")
