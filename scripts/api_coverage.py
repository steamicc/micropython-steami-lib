"""Report the public functions and methods of lib/ that no test calls.

Usage: python3 scripts/api_coverage.py [--max-uncovered N]

The public API is the one of the online editor (scripts/extract_api.py). The
tests are tests/scenarios/*.yaml, mock and hardware, tests/vectors/*.json and
tests/test_*_mock.py. Everything is parsed, nothing is run:

- a method is covered when one test file names its module (test_<module>_*.py
  does) and one of the public classes that have it (the driver_class of a
  scenario counts), and calls or reads an attribute of that name. An inherited
  method is counted once, in the class that defines it;
- a function is covered when one test file names its module and calls it;
- a name in a string counts in a file that uses getattr(), as in
  getattr(sensor, "read")(); the scripts sent to the board are strings too: they
  are parsed as Python.

It is an estimate: two classes used in the same file cover each other for a
name they share, and a method that only another method calls is not covered.
It finds the public name that was added and never tried.

Without --max-uncovered the result is for information, and the command succeeds.
With it, more than N uncovered names fail.
"""

import argparse
import ast
import json
import re
import sys
import warnings
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from extract_api import Library, Resolver  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class Usage:
    """What one test file names and calls."""

    def __init__(self):
        self.words = set()  # every identifier, also those inside strings
        self.members = set()  # .name, called or read
        self.calls = set()  # name(...)
        self.texts = set()  # strings that are one identifier
        self.has_getattr = False
        self.any_class = False  # the file is about a driver, without naming its class

    def names(self, module, cls):
        return module in self.words and (cls is None or self.any_class or cls in self.words)

    def add_code(self, code):
        """Add Python code. Text that is not Python only gives its words."""
        self.words.update(re.findall(r"[A-Za-z_]\w*", code))
        try:
            with warnings.catch_warnings():  # the escapes of a text that is not Python
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(code)
        except (SyntaxError, ValueError):
            return
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.members.add(node.attr)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.calls.add(node.func.id)
                self.has_getattr |= node.func.id == "getattr"
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if node.value.isidentifier():
                    self.texts.add(node.value)
                elif "(" in node.value:
                    self.add_code(_dedented(node.value))

    def uses(self, name):
        return name in self.members or (self.has_getattr and name in self.texts)


def _dedented(text):
    lines = text.expandtabs().splitlines()
    margins = [len(line) - len(line.lstrip()) for line in lines if line.strip()]
    margin = min(margins, default=0)
    return "\n".join(line[margin:] for line in lines)


def scenario_usage(path):
    """The usage of a scenario: its driver, its scripts and the methods it calls."""
    scenario = yaml.safe_load(path.read_text(encoding="utf-8"))
    usage = Usage()
    modules = [scenario.get("module_name") or scenario.get("driver"), scenario.get("driver_class")]
    usage.words.update(name for name in modules if name)
    usage.add_code(scenario.get("mock_init") or "")
    for test in scenario.get("tests", []):
        usage.add_code(test.get("script") or "")
        for step in (test, *test.get("setup", [])):
            if "method" in step:
                usage.members.add(step["method"])
    return usage


def vectors_usage(path):
    """The usage of the test cases shared with arduino-steami-lib, for one driver."""
    vectors = json.loads(path.read_text(encoding="utf-8"))
    usage = Usage()
    usage.any_class = True
    usage.words.add(vectors.get("driver"))
    for case in vectors.get("cases", []):
        usage.members.update(step["call"] for step in case.get("steps", []) if "call" in step)
    return usage


def usages_of(tests):
    """The usage of each scenario, each file of vectors and each mock test of a folder."""
    usages = [scenario_usage(path) for path in sorted((tests / "scenarios").glob("*.yaml"))]
    usages += [vectors_usage(path) for path in sorted((tests / "vectors").glob("*.json"))]
    for path in sorted(tests.glob("test_*_mock.py")):
        usage = Usage()
        words = path.stem.split("_")[1:]  # test_steami_screen_text_mock: steami, steami_screen...
        usage.words.update("_".join(words[:end]) for end in range(1, len(words)))
        usage.add_code(path.read_text(encoding="utf-8"))
        usages.append(usage)
    return usages


def _defining_class(resolver, node, path, method):
    """(file, class) that defines a method of a class: itself or one of its bases."""
    for base, where in resolver._mro(node, path):
        for item in base.body:
            if getattr(item, "name", None) == method or any(
                getattr(target, "id", None) == method for target in getattr(item, "targets", ())
            ):
                return where, base.name
    return path, node.name


def public_api(lib):
    """(file, class or None, name) -> the (module, class or None) that give it, public only."""
    resolver = Resolver(Library(lib))
    api = {}
    for module in resolver.library.roots:
        path = resolver.library.files[module]
        for public in resolver.exported(path):
            kind, node, where = resolver.definition(path, public)
            if kind == "function":
                api.setdefault((where, None, public), set()).add((module, None))
            elif kind == "class":
                for method in resolver.describe_class(node, where)["methodes"]:
                    key = (*_defining_class(resolver, node, where, method), method)
                    api.setdefault(key, set()).add((module, public))
    return api


def uncovered(lib, tests):
    """(number of public names, {folder of lib/: [the names that no test calls]})."""
    api = public_api(lib)
    usages = usages_of(tests)
    missing = {}
    for (path, owner, name), places in sorted(api.items(), key=str):
        covered = any(
            usage.names(module, cls)
            and (usage.uses(name) or (cls is None and name in usage.calls))
            for module, cls in places
            for usage in usages
        )
        if not covered:
            package = path.relative_to(lib).parts[0]
            missing.setdefault(package, []).append(f"{owner}.{name}" if owner else name)
    return len(api), missing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lib", default=ROOT / "lib", type=Path)
    parser.add_argument("--tests", default=ROOT / "tests", type=Path)
    parser.add_argument("--max-uncovered", default=None, type=int, metavar="N")
    args = parser.parse_args(argv)

    total, missing = uncovered(args.lib, args.tests)
    count = sum(map(len, missing.values()))
    print(f"Public API called by the tests: {total - count} of {total} names.")
    for package, names in missing.items():
        print(f"  {package}: {len(names)} not called: {', '.join(names)}")
    if args.max_uncovered is not None and count > args.max_uncovered:
        print(f"{count} names are not called, {args.max_uncovered} at most are accepted.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
