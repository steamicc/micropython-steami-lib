"""Tests for scripts/firmware_names.py, over a small ELF made here."""

import importlib.util
import struct
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).parent.parent
_spec = importlib.util.spec_from_file_location(
    "firmware_names", REPO / "scripts" / "firmware_names.py"
)
names = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(names)

FLASH = 0x08000000
RAM = 0x20000000


def delegations(elf_path, computed=("sys",)):
    """What the build of MicroPython writes about the modules that compute names."""
    header = elf_path.parent / "genhdr" / "moduledefs.h"
    header.parent.mkdir(exist_ok=True)
    entries = [
        f"    {{ MP_ROM_PTR(&mp_module_{name}), mp_module_{name}_attr }}, \\\n"
        for name in computed
    ]
    header.write_text(
        "#define MICROPY_REGISTERED_MODULES \\\n    MODULE_DEF_GC \\\n// MICROPY_REGISTERED_MODULES\n"
        "#define MICROPY_MODULE_DELEGATIONS \\\n"
        + "".join(entries)
        + "// MICROPY_MODULE_DELEGATIONS\n"
    )


class Firmware:
    """A flash image with symbols, in the layout of the tables of MicroPython."""

    def __init__(self):
        self.image = bytearray(b"\0" * 16)
        self.symbols = {}
        self.qstrs = []

    def put(self, data, symbol=None):
        self.image += b"\0" * (-len(self.image) % 4)
        address = FLASH + len(self.image)
        self.image += data
        if symbol:
            self.symbols[symbol] = (address, len(data))
        return address

    def words(self, *values, symbol=None):
        return self.put(struct.pack(f"<{len(values)}I", *values), symbol)

    def pool(self, previous, texts, symbol):
        strings = [self.put(t.encode() + b"\0") for t in texts]
        total = len(self.qstrs)
        self.qstrs += texts
        # The top bit: the pool is sorted.
        return self.words(previous, total | 1 << 31, 10, len(texts), 0, 0, *strings, symbol=symbol)

    def key(self, name):
        return self.qstrs.index(name) << 3 | 2

    def module(self, members, table=None):
        """The address of a module object with these members."""
        if table is None:
            pairs = [word for m in members for word in (self.key(m), 1)]
            table = self.words(*pairs)
        members = self.words(0, len(members) << 3 | 7, len(members), table)
        return self.words(0, members)

    def write(self, path):
        strings, symbols = b"\0", struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0)
        for name, (address, size) in self.symbols.items():
            symbols += struct.pack("<IIIBBH", len(strings), address, size, 0x11, 0, 1)
            strings += name.encode() + b"\0"
        image = bytes(self.image)
        at = 52 + 32
        at_symbols = at + len(image)
        at_strings = at_symbols + len(symbols)
        at_sections = at_strings + len(strings)
        header = b"\x7fELF\1\1\1" + b"\0" * 9
        header += struct.pack(
            "<HHIIIIIHHHHHH", 2, 40, 1, 0, 52, at_sections, 0, 52, 32, 1, 40, 3, 0
        )
        segment = struct.pack("<8I", 1, at, FLASH, FLASH, len(image), len(image), 5, 4)
        sections = struct.pack("<10I", *[0] * 10)
        sections += struct.pack("<10I", 0, 2, 0, 0, at_symbols, len(symbols), 2, 1, 4, 16)
        sections += struct.pack("<10I", 0, 3, 0, 0, at_strings, len(strings), 0, 0, 1, 0)
        path.write_bytes(header + segment + image + symbols + strings + sections)
        delegations(path)
        return path


FIRST = ["", "__dir__", "sin", "print", "__name__", "sleep", "sys", "__getattr__"]
SECOND = ["cos", "math", "builtins", "__main__", "time", "gc"]


def firmware(modules, frozen=(), missing=()):
    """A firmware with these modules, {name: members or an address of a dict}."""
    made = Firmware()
    static = made.pool(0, FIRST[:3], "mp_qstr_const_pool_static")
    main = made.pool(static, FIRST[3:], "mp_qstr_const_pool")
    made.pool(main, SECOND, "mp_qstr_frozen_const_pool")
    objects = {
        name: made.words(0, members) if isinstance(members, int) else made.module(members)
        for name, members in modules.items()
    }
    pairs = [(made.key(name), address) for name, address in objects.items()]
    made.words(*[w for pair in pairs[:1] for w in pair], symbol="mp_builtin_module_table")
    made.words(
        *[w for pair in pairs[1:] for w in pair], symbol="mp_builtin_extensible_module_table"
    )
    for name, address in objects.items():
        made.symbols[f"mp_module_{name}"] = (address, 8)
    made.put(b"".join(f.encode() + b"\0" for f in frozen) + b"\0", "mp_frozen_names")
    for symbol in missing:
        del made.symbols[symbol]
    return made


MODULES = {"builtins": ["print"], "math": ["__name__", "sin", "cos"]}


def test_names_of_the_modules_mock(tmp_path):
    elf = names.read_elf(firmware(MODULES).write(tmp_path / "f.elf"))
    # From each pool of strings: sin is in the first one, print in the second, cos in the last.
    assert names.module_names(elf) == {
        "builtins": ["print"],
        "math": ["__name__", "cos", "sin"],
    }


def test_main_is_left_out_mock(tmp_path):
    made = firmware({**MODULES, "__main__": RAM + 0xED8})
    found = names.module_names(names.read_elf(made.write(tmp_path / "f.elf")))
    assert "__main__" not in found


def test_another_module_in_ram_fails_mock(tmp_path):
    elf = names.read_elf(firmware({**MODULES, "gc": RAM}).write(tmp_path / "f.elf"))
    with pytest.raises(names.NamesError, match="gc"):
        names.module_names(elf)


def test_a_key_that_is_not_a_qstr_fails_mock(tmp_path):
    made = firmware(MODULES)
    made.words(made.key("gc"), made.module([None], made.words(FLASH, 1)), symbol="x")
    made.symbols["mp_builtin_module_table"] = made.symbols["x"]
    elf = names.read_elf(made.write(tmp_path / "f.elf"))
    with pytest.raises(names.NamesError, match="gc"):
        names.module_names(elf)


def test_only_sys_computes_names_mock(tmp_path):
    path = firmware({**MODULES, "sys": ["__name__", "sleep"]}).write(tmp_path / "f.elf")
    assert names.firmware_names(path, tmp_path)["modules"]["sys"] == ["sleep"]
    delegations(path, ["sys", "math"])
    with pytest.raises(names.NamesError, match="math"):
        names.firmware_names(path, tmp_path)


def test_without_what_the_build_says_of_computed_names_mock(tmp_path):
    path = firmware(MODULES).write(tmp_path / "f.elf")
    header = tmp_path / "genhdr" / "moduledefs.h"
    header.write_text("// another version of MicroPython\n")
    with pytest.raises(names.NamesError, match=r"moduledefs\.h"):
        names.firmware_names(path, tmp_path)
    header.unlink()
    with pytest.raises(names.NamesError, match=r"moduledefs\.h"):
        names.firmware_names(path, tmp_path)


def test_a_module_with_getattr_fails_mock(tmp_path):
    elf = names.read_elf(firmware({**MODULES, "gc": ["__getattr__"]}).write(tmp_path / "f.elf"))
    with pytest.raises(names.NamesError, match="gc"):
        names.module_names(elf)


def test_a_hole_between_the_pools_fails_mock(tmp_path):
    made = firmware(MODULES)
    at = made.symbols["mp_qstr_frozen_const_pool"][0] - FLASH + 4
    struct.pack_into("<I", made.image, at, len(FIRST) + 1)
    with pytest.raises(names.NamesError, match="pool"):
        names.module_names(names.read_elf(made.write(tmp_path / "f.elf")))


def test_what_is_in_ram_is_not_read_mock(tmp_path):
    made = firmware(MODULES)
    path = made.write(tmp_path / "f.elf")
    data = bytearray(path.read_bytes())
    # A segment that can be written: its content changes at run time.
    struct.pack_into("<I", data, 52 + 24, 6)
    path.write_bytes(data)
    with pytest.raises(names.NamesError, match="firmware image"):
        names.module_names(names.read_elf(path))


@pytest.mark.parametrize(
    "symbol",
    ["mp_qstr_frozen_const_pool", "mp_builtin_module_table", "mp_builtin_extensible_module_table"],
)
def test_a_missing_symbol_fails_mock(tmp_path, symbol):
    elf = names.read_elf(firmware(MODULES, missing=[symbol]).write(tmp_path / "f.elf"))
    with pytest.raises(names.NamesError, match=symbol):
        names.module_names(elf)


def test_a_file_that_is_not_an_elf_fails_mock(tmp_path):
    (tmp_path / "f.elf").write_bytes(b"\x7fELF\2\1\1" + b"\0" * 60)
    with pytest.raises(names.NamesError, match="ELF"):
        names.read_elf(tmp_path / "f.elf")


TIME = (
    '"""Doc."""\n'
    "from utime import *\n"
    "from micropython import const\n"
    "_X = const(1)\n"
    "NOW: int = 3\n"
    "def strftime(datefmt, ts):\n"
    "    inner = 1\n"
)
WITH_TIME = {**MODULES, "time": ["__name__", "sleep"]}


def fork(tmp_path, sources):
    for name, text in sources.items():
        path = tmp_path / "fork/lib/micropython-lib/python-stdlib" / name / f"{name}.py"
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path / "fork"


def test_a_frozen_module_over_a_c_module_mock(tmp_path):
    made = firmware(WITH_TIME, frozen=["_boot.py", "steami/__init__.py", "time.py"])
    found = names.firmware_names(
        made.write(tmp_path / "f.elf"), fork(tmp_path, {"time": TIME, "math": "a = 1\n"})
    )
    assert found == {
        "python": ["print"],
        # math.py is not in this firmware.
        "modules": {
            "math": ["cos", "sin"],
            "time": ["NOW", "const", "sleep", "strftime"],
        },
    }


def test_a_frozen_module_without_its_source_fails_mock(tmp_path):
    made = firmware(WITH_TIME, frozen=["time.py"])
    with pytest.raises(names.NamesError, match=r"time\.py"):
        names.firmware_names(made.write(tmp_path / "f.elf"), fork(tmp_path, {}))


def test_a_frozen_module_that_hides_the_c_module_mock(tmp_path):
    made = firmware(WITH_TIME, frozen=["time.py"])
    found = names.firmware_names(
        made.write(tmp_path / "f.elf"), fork(tmp_path, {"time": "import gc\nA, B = 1, 2\n"})
    )
    assert found["modules"]["time"] == ["A", "B", "gc"]


def test_a_frozen_module_with_getattr_fails_mock(tmp_path):
    made = firmware(WITH_TIME, frozen=["time.py"])
    source = "def __getattr__(name):\n    return 1\n"
    with pytest.raises(names.NamesError, match="computes"):
        names.firmware_names(made.write(tmp_path / "f.elf"), fork(tmp_path, {"time": source}))


def test_a_statement_that_is_not_understood_fails_mock(tmp_path):
    made = firmware(WITH_TIME, frozen=["time.py"])
    source = "if True:\n    a = 1\n"
    with pytest.raises(names.NamesError, match="line 1"):
        names.firmware_names(made.write(tmp_path / "f.elf"), fork(tmp_path, {"time": source}))


@pytest.fixture
def command(tmp_path):
    """The arguments of the script, with a file that is right for the firmware."""
    elf = firmware(MODULES).write(tmp_path / "f.elf")
    args = [str(elf), "--fork", str(tmp_path), "--file", str(tmp_path / "names.json")]
    code = names.main(args)
    assert code == 0
    return args


def test_the_check_of_the_right_file_mock(command):
    code = names.main([*command, "--check"])
    assert code == 0


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('"cos"', '"cos",\n"tan"', "math: - tan"),
        ('"cos",', "", "math: + cos"),
        ('"print"', "", "builtins: + print"),
        ('"math"', '"maths"', "math: a new module"),
        ('"math"', '"maths"', "maths: not in the firmware any more"),
    ],
)
def test_the_check_of_another_file_mock(command, tmp_path, capsys, old, new, said):
    path = tmp_path / "names.json"
    path.write_text(path.read_text().replace(old, new))
    before = path.read_text()
    code = names.main([*command, "--check"])
    assert code == 1
    out = capsys.readouterr().out
    assert said in out.splitlines()
    assert "make micropython-update micropython-firmware firmware-names" in out
    assert path.read_text() == before


def test_the_kept_file_mock():
    kept = names.json.loads(names.NAMES_FILE.read_text(encoding="utf-8"))
    assert names.NAMES_FILE.read_text(encoding="utf-8") == names.serialise(kept)
    assert "OSError" in kept["python"] and "FileNotFoundError" not in kept["python"]
    assert {"bootloader", "mem32", "Pin"} <= set(kept["modules"]["machine"])
    assert {"strftime", "time_ns"} <= set(kept["modules"]["time"])
    assert "monotonic" not in kept["modules"]["time"]


def test_the_pull_request_workflow_checks_the_names_mock():
    workflows = REPO / ".github" / "workflows"
    steps = yaml.safe_load((workflows / "firmware.yml").read_text())["jobs"]["firmware"]["steps"]
    build = next(
        i for i, s in enumerate(steps) if "build-micropython-firmware" in s.get("uses", "")
    )
    checks = [i for i, s in enumerate(steps) if "firmware_names.py" in s.get("run", "")]
    assert len(checks) == 1
    assert checks[0] > build
    assert "--check" in steps[checks[0]]["run"]
    assert steps[checks[0]]["if"] == steps[build]["if"]
    # A release never stops for it.
    assert "firmware_names" not in (workflows / "release.yml").read_text()
