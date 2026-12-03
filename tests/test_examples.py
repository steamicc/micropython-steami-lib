"""Validate example files: syntax, method names, and basic consistency."""

import ast
import importlib.util
import math
import random
import sys
import time
import types
from pathlib import Path

import pytest

LIB_DIR = Path(__file__).parent.parent / "lib"


def _discover_examples():
    """Yield (driver_dir, example_path) for every example file."""
    for driver_dir in sorted(LIB_DIR.iterdir()):
        examples_dir = driver_dir / "examples"
        if not examples_dir.is_dir():
            continue
        for example in sorted(examples_dir.glob("*.py")):
            yield driver_dir, example


def _discover_driver_methods(driver_dir):
    """Return the set of all method names from a driver's Python files."""
    # Find the module directory (may differ from driver dir name)
    module_dirs = [
        d for d in driver_dir.iterdir()
        if d.is_dir() and (d / "device.py").exists()
    ]
    if not module_dirs:
        return set()

    # Prefer module dir matching driver name, else first alphabetically.
    driver_module = driver_dir.name.replace("-", "_")
    preferred = next((d for d in module_dirs if d.name == driver_module), None)
    module_dir = preferred or sorted(module_dirs, key=lambda d: d.name)[0]

    methods = set()
    # Scan all .py files in the module (device.py, pin.py, etc.)
    for py_file in module_dir.glob("*.py"):
        if py_file.name == "__init__.py" or py_file.name == "const.py":
            continue
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
        except SyntaxError as e:
            pytest.fail(f"Syntax error in driver {py_file}: {e}")

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        methods.add(item.name)
    return methods


STEAMI_PKG = LIB_DIR / "steami" / "steami"

# Methods that are NOT from the driver but may appear on driver variables due
# to MicroPython patterns. Keep this list minimal: only names that cause false
# positives. The steami classes get their own methods (_steami_class_methods).
NON_DRIVER_METHODS = {
    "sleep_ms", "sleep_us", "ticks_ms", "ticks_us", "ticks_diff",
    "collect", "mem_free", "mem_alloc",
}


def _class_methods(node):
    """Names of the methods defined in the body of a ClassDef node."""
    return {
        item.name
        for item in node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _steami_class_methods():
    """Return {class name: method names} for every class of the steami package.

    A class gets its own methods, those of its steami bases (Handle) and,
    for a base imported from another driver (steami.Screen subclasses
    steami_screen.Screen), every method of that driver.
    """
    own, bases = {}, {}
    for py_file in sorted(STEAMI_PKG.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        drivers = {}  # local name -> driver dir, for names imported from one
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root != "steami" and (LIB_DIR / root).is_dir():
                    for alias in node.names:
                        drivers[alias.asname or alias.name] = LIB_DIR / root
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                own[node.name] = _class_methods(node)
                bases[node.name] = [
                    drivers.get(base.id, base.id)
                    for base in node.bases
                    if isinstance(base, ast.Name)
                ]

    def resolve(name):
        methods = set(own[name])
        for base in bases[name]:
            if isinstance(base, Path):
                methods |= _discover_driver_methods(base)
            elif base in own:
                methods |= resolve(base)
        return methods

    return {name: resolve(name) for name in own}


def _check_driver_calls(driver_dir, source):
    """Return (skip reason, [(line, method)]) for the driver calls of source.

    A variable assigned from a name imported from the driver may call any
    method of the driver; one assigned from a steami class (from steami
    import Screen, Distance...) only the methods of that class. The skip
    reason is None when the check ran. lib/steami has no device.py: its
    examples are checked against the steami classes alone.
    """
    driver_methods = _discover_driver_methods(driver_dir)
    if not driver_methods and driver_dir.name != "steami":
        return f"No device.py found in {driver_dir.name}", []

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return "Syntax error (covered by test_syntax_valid)", []

    # Names imported from the driver, each with the methods its objects have.
    steami_methods = None
    driver_imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            root = node.module.split(".")[0]
            if root not in driver_dir.name.replace("-", "_"):
                continue
            for alias in node.names:
                methods = driver_methods
                if root == "steami":
                    if steami_methods is None:
                        steami_methods = _steami_class_methods()
                    methods = steami_methods.get(alias.name, set())
                driver_imports[alias.asname or alias.name] = methods

    if not driver_imports:
        return "No driver import found", []

    # Variables assigned from a driver constructor, with their methods.
    driver_vars = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            func = node.value.func
            func_name = None
            if isinstance(func, ast.Name):
                func_name = func.id
            elif isinstance(func, ast.Attribute):
                func_name = func.attr
            if func_name in driver_imports:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        driver_vars[target.id] = driver_imports[func_name]

    if not driver_vars:
        return "Could not identify driver variable", []

    missing = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            obj = node.func.value
            if isinstance(obj, ast.Name) and obj.id in driver_vars:
                method = node.func.attr
                if method not in driver_vars[obj.id] and method not in NON_DRIVER_METHODS:
                    missing.append((node.lineno, method))
    return None, sorted(missing)


# Build test parameters
_examples = list(_discover_examples())


@pytest.mark.parametrize(
    "driver_dir,example_path",
    _examples,
    ids=[f"{d.name}/{e.name}" for d, e in _examples],
)
class TestExampleValidation:
    """Validate each example file."""

    def test_syntax_valid(self, driver_dir, example_path):
        """Example file must be valid Python syntax."""
        source = example_path.read_text(encoding="utf-8")
        try:
            compile(source, str(example_path), "exec")
        except SyntaxError as e:
            pytest.fail(f"Syntax error in {example_path}: {e}")

    def test_has_final_newline(self, driver_dir, example_path):
        """Example file should end with a newline."""
        content = example_path.read_bytes()
        if content and content[-1:] != b"\n":
            pytest.fail(f"{example_path.name} is missing a final newline")

    def test_no_bare_except(self, driver_dir, example_path):
        """Example should not use bare except: (project convention)."""
        source = example_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return  # Covered by test_syntax_valid

        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                pytest.fail(
                    f"{example_path.name}:{node.lineno} uses bare 'except:' "
                    f"— use 'except Exception:' instead"
                )

    def test_method_calls_exist_in_driver(self, driver_dir, example_path):
        """Method calls on driver objects should match actual driver API."""
        skip, missing = _check_driver_calls(
            driver_dir, example_path.read_text(encoding="utf-8")
        )
        if skip:
            pytest.skip(f"{skip} in {example_path.name}")
        if missing:
            details = ", ".join(
                f"line {line}: .{method}()" for line, method in missing
            )
            pytest.fail(
                f"{example_path.name} calls methods not found in "
                f"{driver_dir.name}/device.py: {details}"
            )


# ----- The driver-call check itself -----


def _calls(driver, source):
    """(skip reason, missing calls) of the driver-call check on source."""
    return _check_driver_calls(LIB_DIR / driver, source)


def test_steami_screen_object_may_not_call_a_sensor_method():
    # steami.Screen has begin() (Handle) and the steami_screen drawing API,
    # but no read(): only the steami classes that have it may call it.
    source = (
        "from steami import Screen\n"
        "screen = Screen()\n"
        "screen.begin()\n"
        "screen.title('Hi')\n"
        "screen.chip()\n"
        "screen.read()\n"
    )
    assert _calls("steami_screen", source) == (None, [(6, "read")])


def test_steami_sensor_object_gets_its_own_class_methods_only():
    source = (
        "from steami import Distance\n"
        "distance = Distance()\n"
        "distance.begin()\n"
        "distance.is_available()\n"
        "distance.read()\n"
        "distance.cm()\n"
        "distance.title('Hi')\n"
    )
    assert _calls("steami_screen", source) == (None, [(7, "title")])


def test_steami_examples_are_checked_against_the_steami_classes():
    # lib/steami has no device.py: its examples use the class methods only.
    source = (
        "from steami import Temperature\n"
        "temperature = Temperature()\n"
        "temperature.read()\n"
        "temperature.set_offset(1)\n"
        "temperature.cm()\n"
    )
    assert _calls("steami", source) == (None, [(5, "cm")])


def test_other_drivers_do_not_get_the_steami_methods():
    # begin(), status(), chip()... belong to the steami classes, not to the
    # other drivers: a BME280 object calling them is reported.
    source = (
        "from bme280 import BME280\n"
        "sensor = BME280(i2c)\n"
        "sensor.read()\n"
        "sensor.begin()\n"
        "sensor.is_available()\n"
        "sensor.status()\n"
        "sensor.error()\n"
        "sensor.chip()\n"
        "sleep_ms(10)\n"
    )
    assert _calls("bme280", source) == (
        None,
        [(4, "begin"), (5, "is_available"), (6, "status"), (7, "error"), (8, "chip")],
    )


def test_steami_classes_inherit_handle_and_the_wrapped_driver():
    methods = _steami_class_methods()
    assert {"begin", "is_available", "status", "error", "chip"} <= methods["Distance"]
    assert {"read", "cm"} <= methods["Distance"]
    assert "title" not in methods["Distance"]
    # steami.Screen(Handle, steami_screen.Screen)
    assert {"begin", "title", "gauge", "show"} <= methods["Screen"]
    assert "read" not in methods["Screen"]


# ----- Example-specific checks -----


def test_compass_demo_smooths_the_heading():
    # The raw LIS2MDL heading jitters by a few degrees on a still board
    # (#371): the demo must turn on the heading low-pass filter, with the
    # same alpha as the Arduino DigitalCompass example (setHeadingFilter(0.2f)).
    path = LIB_DIR / "steami_screen" / "examples" / "compass_demo.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    alphas = [
        node.args[0].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "set_heading_filter"
        and node.args
        and isinstance(node.args[0], ast.Constant)
    ]
    assert alphas == [0.2]


def _load_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _weather_station_gauge_colors(monkeypatch, v1c):
    """Run weather_station.py for one loop on page 1; the gauge colours drawn.

    The steami classes are fakes: RIGHT is pressed once, so the first loop
    draws the Humidity page, and sleep_ms() then stops the program.
    """
    from tests.fake_machine import micropython_stub

    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    screen_dir = LIB_DIR / "steami_screen" / "steami_screen"
    const = _load_file("_weather_const", screen_dir / "const.py")
    gauges = []

    class Part:
        RIGHT = "right"

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

        def begin(self):
            return True

        def read(self):
            return 50.0

        def heading(self):
            return 0.0

    class Screen(Part):
        def gauge(self, value, **kwargs):
            gauges.append(kwargs["color"])

    class Buttons(Part):
        pressed = ["RIGHT"]

        def was_pressed(self, name):
            if name in self.pressed:
                self.pressed.remove(name)
                return True
            return False

    class Gesture(Part):
        def begin(self):
            return not v1c

    class Board:
        def is_v1c(self):
            return v1c

        def print_info(self):
            pass

    steami = types.ModuleType("steami")
    steami.Screen, steami.Buttons, steami.Gesture = Screen, Buttons, Gesture
    steami.Temperature = steami.Humidity = steami.Pressure = steami.Compass = Part
    steami.Steami = Board()
    steami_screen = types.ModuleType("steami_screen")
    for name in ("BLACK", "DARK", "GRAY", "LIGHT", "WHITE", "GREEN", "RED", "BLUE"):
        setattr(steami_screen, name, getattr(const, name))
    monkeypatch.setitem(sys.modules, "steami", steami)
    monkeypatch.setitem(sys.modules, "steami_screen", steami_screen)

    def stop(ms):
        raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep_ms", stop, raising=False)
    path = LIB_DIR / "steami" / "examples" / "weather_station.py"
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), {"__name__": "__main__"})
    return const, gauges


def test_weather_station_gauge_stands_out_from_its_track_on_the_grey_screen(monkeypatch):
    # gauge() draws its track in DARK (grey 6). BLUE is grey 6 too on the
    # SSD1327, so the filled arc would not show: on V1a/V1b the example
    # lifts it to grey 10, as the Arduino WeatherStation example (5.10).
    const, gauges = _weather_station_gauge_colors(monkeypatch, v1c=False)
    colors = _load_file(
        "_weather_colors", LIB_DIR / "steami_screen" / "steami_screen" / "colors.py"
    )
    assert len(gauges) == 1
    assert colors.rgb_to_gray4(gauges[0]) == 10
    assert colors.rgb_to_gray4(gauges[0]) - colors.rgb_to_gray4(const.DARK) >= 3


def test_weather_station_gauge_is_blue_on_the_colour_screen(monkeypatch):
    const, gauges = _weather_station_gauge_colors(monkeypatch, v1c=True)
    assert gauges == [const.BLUE]


def _run_pads_example(monkeypatch, contact_levels, expander=True):
    """Run pads.py with fake modules; return what the LED pad was told.

    P24 reads each level of contact_levels in turn, then sleep_ms() stops the
    program with KeyboardInterrupt, as Ctrl-C would. With expander=False,
    Pad.begin() returns False, as when the expander does not answer. The LED
    pad records "output" for set_output() (released) and each written value.
    """
    from tests.fake_machine import micropython_stub

    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    const = _load_file("_pads_const", LIB_DIR / "steami" / "steami" / "const.py")
    writes = []
    levels = list(contact_levels)

    class FakePad:
        def __init__(self, pad):
            assert pad in (const.PAD_P24, const.PAD_P28)
            self.pad = pad

        def begin(self):
            return expander

        def set_input(self, pullup=True):
            assert self.pad == const.PAD_P24
            assert pullup is True

        def set_output(self):
            assert self.pad == const.PAD_P28
            writes.append("output")

        def write(self, value):
            assert self.pad == const.PAD_P28
            writes.append(int(value))

        def read(self):
            assert self.pad == const.PAD_P24
            return levels.pop(0)

    steami = types.ModuleType("steami")
    steami.Pad = FakePad
    steami.PAD_P24, steami.PAD_P28 = const.PAD_P24, const.PAD_P28
    steami.tone = lambda *args: None
    steami.no_tone = lambda: None
    monkeypatch.setitem(sys.modules, "steami", steami)

    def sleep_ms(ms):
        if not levels:
            raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep_ms", sleep_ms, raising=False)
    path = LIB_DIR / "steami" / "examples" / "pads.py"
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), {"__name__": "__main__"})
    return writes


def test_pads_example_sinks_the_led_current_through_the_open_drain_pad(monkeypatch):
    # The MCP23009E outputs are open-drain: a 1 leaves the pad floating, so
    # the LED is wired from 3V3 to P28 and lights when the pad is driven to
    # 0. The pad starts released (LED off), goes to 0 while P24 is grounded,
    # back to 1 when P24 opens, and is released again on Ctrl-C.
    writes = _run_pads_example(monkeypatch, [1, 0, 0, 1])
    assert writes == ["output", 1, 0, 1, 1]


def test_pads_example_prints_why_it_stops_without_the_expander(monkeypatch, capsys):
    # The STeaMi firmware never prints the value of a SystemExit: the example
    # prints its message, then raises a bare SystemExit.
    with pytest.raises(SystemExit) as stop:
        _run_pads_example(monkeypatch, [], expander=False)
    assert stop.value.code is None
    assert "The MCP23009E expander (I2C 0x20) did not answer." in capsys.readouterr().out


def test_sound_level_example_prints_why_it_stops_without_the_microphone(monkeypatch, capsys):
    # Same rule as pads.py: a bare SystemExit after the printed message, and
    # the microphone is not used once begin() failed.
    calls = []

    class FakeMicrophone:
        def begin(self):
            calls.append("begin")
            return False

        def __getattr__(self, name):
            calls.append(name)
            return lambda *args: None

    im34dt05 = types.ModuleType("im34dt05")
    im34dt05.IMP34DT05 = FakeMicrophone
    monkeypatch.setitem(sys.modules, "im34dt05", im34dt05)
    path = LIB_DIR / "im34dt05" / "examples" / "sound_level.py"
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
    with pytest.raises(SystemExit) as stop:
        exec(code, {"__name__": "__main__"})
    assert stop.value.code is None
    assert capsys.readouterr().out == "Microphone not detected\n"
    assert calls == ["begin"]


# ----- IMP34DT05 examples ported from the Arduino ones -----

MIC_EXAMPLES = LIB_DIR / "im34dt05" / "examples"
MIC_MISSING = "Microphone not detected - check that this is a STeaMi board.\n"


def _mic_functions(monkeypatch):
    """compute_rms() and rms_to_dbfs() of the real driver (pure Python)."""
    import importlib

    from tests.fake_machine.im34dt05_cmod import FakeIm34dt05
    from tests.runner.executor import cleanup_driver, load_driver_mock

    monkeypatch.setitem(sys.modules, "_im34dt05", FakeIm34dt05())
    load_driver_mock("im34dt05", None)
    try:
        driver = importlib.import_module("im34dt05")
        return driver.compute_rms, driver.rms_to_dbfs
    finally:
        cleanup_driver("im34dt05")


class _ScriptedMic:
    """IMP34DT05 stand-in that plays scripted measures on a fake clock.

    levels: (rms, peak, dbfs, db_spl) of the windows, one per level();
    level_ready() is True while some are left. frequencies: values of
    dominant_frequency_hz(). dbfs: values of level_dbfs() (-60 once used
    up). frames: lists of samples for readinto(). level() moves the clock
    by the window, readinto() by the frame. When the scripted values run
    out, the next call raises KeyboardInterrupt, as Ctrl-C would.
    """

    def __init__(self, clock, present=True, levels=(), frequencies=(), dbfs=(), frames=()):
        self.clock = clock
        self.present = present
        self.levels = list(levels)
        self.frequencies = list(frequencies)
        self.dbfs = list(dbfs)
        self.frames = list(frames)
        self.window_ms = 100
        self.calls = []

    def begin(self):
        self.calls.append("begin")
        return self.present

    def end(self):
        self.calls.append("end")

    def set_level_window_ms(self, ms):
        self.window_ms = ms

    def level_ready(self):
        if not self.levels:
            raise KeyboardInterrupt
        return True

    def level(self):
        self.clock[0] += self.window_ms
        return self.levels.pop(0)

    def level_dbfs(self):
        return self.dbfs.pop(0) if self.dbfs else -60.0

    def dominant_frequency_hz(self):
        if not self.frequencies:
            raise KeyboardInterrupt
        self.clock[0] += 35
        return self.frequencies.pop(0)

    def readinto(self, buf, block=False):
        if not self.frames:
            raise KeyboardInterrupt
        frame = self.frames.pop(0)
        for i, sample in enumerate(frame):
            buf[i] = sample
        self.clock[0] += 20
        return len(frame)


class _FakePin:
    """machine.Pin that records the levels written: True on, False off."""

    OUT, IN, PULL_UP = "out", "in", "pull_up"

    def __init__(self, pins, inputs, name, mode=None, pull=None):
        self.name = name
        self.inputs = inputs
        self.written = []
        pins[name] = self

    def value(self, level=None):
        if level is None:
            return self.inputs.get(self.name, 1)
        self.written.append(bool(level))
        return None

    def on(self):
        self.written.append(True)

    def off(self):
        self.written.append(False)


def _run_mic_example(monkeypatch, name, mic, clock, inputs=None, modules=None):
    """Run lib/im34dt05/examples/<name> over the scripted microphone.

    Returns (SystemExit code or "end", {pin name: _FakePin}, steami calls).
    """
    compute_rms, rms_to_dbfs = _mic_functions(monkeypatch)
    pins, tones = {}, []
    inputs = inputs or {}

    im34dt05 = types.ModuleType("im34dt05")
    im34dt05.IMP34DT05 = lambda: mic
    im34dt05.compute_rms = compute_rms
    im34dt05.rms_to_dbfs = rms_to_dbfs
    machine = types.ModuleType("machine")
    machine.Pin = lambda *args: _FakePin(pins, inputs, *args)
    machine.Pin.OUT, machine.Pin.IN, machine.Pin.PULL_UP = "out", "in", "pull_up"
    machine.I2C = lambda bus: object()
    steami = types.ModuleType("steami")
    steami.tone = lambda frequency, duration_ms=0: tones.append(frequency)
    steami.no_tone = lambda: tones.append(0)
    monkeypatch.setitem(sys.modules, "im34dt05", im34dt05)
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.setitem(sys.modules, "steami", steami)
    for module_name, module in (modules or {}).items():
        monkeypatch.setitem(sys.modules, module_name, module)

    def sleep_ms(ms):
        clock[0] += ms

    monkeypatch.setattr(time, "sleep_ms", sleep_ms, raising=False)
    monkeypatch.setattr(time, "ticks_ms", lambda: clock[0], raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    path = MIC_EXAMPLES / name
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
    try:
        exec(code, {"__name__": "__main__"})
    except SystemExit as stop:
        return stop.code, pins, tones
    return "end", pins, tones


@pytest.mark.parametrize(
    "name",
    ["buzzer_selftest.py", "clap_detector.py", "frequency_meter.py", "voice_activity_detector.py"],
)
def test_mic_examples_print_the_arduino_message_without_the_microphone(monkeypatch, capsys, name):
    clock = [0]
    mic = _ScriptedMic(clock, present=False)
    code, _, tones = _run_mic_example(monkeypatch, name, mic, clock)
    assert code is None
    assert capsys.readouterr().out.endswith(MIC_MISSING)
    assert mic.calls == ["begin"]
    assert tones == []


def test_buzzer_selftest_keeps_the_median_and_names_the_harmonic(monkeypatch, capsys):
    nan = float("nan")
    measures = [
        (2001.0, 2002.0, 2000.0),  # PASS
        (nan, nan, nan),  # silence
        (3000.0, 3000.0, 3000.0),  # PASS
        (7000.0, 7001.0, 6999.0),  # second harmonic
        (4300.0, 4300.0, 4300.0),  # 7.5 % off
    ]
    clock = [0]
    mic = _ScriptedMic(
        clock,
        frequencies=[hz for three in measures for hz in three],
        dbfs=[-62.44, -20.0, -21.0, -22.0, -23.0, -24.0],
    )
    code, _, tones = _run_mic_example(monkeypatch, "buzzer_selftest.py", mic, clock)
    assert code == "end"
    assert mic.window_ms == 50
    assert capsys.readouterr().out.splitlines() == [
        "Background level: -62.4 dBFS",
        "Played 2000 Hz, heard 2001.0 Hz (-20 dBFS): PASS",
        "Played 2500 Hz, heard nan Hz (-21 dBFS): FAIL",
        "Played 3000 Hz, heard 3000.0 Hz (-22 dBFS): PASS",
        "Played 3500 Hz, heard 7000.0 Hz (-23 dBFS): FAIL (harmonic x2)",
        "Played 4000 Hz, heard 4300.0 Hz (-24 dBFS): FAIL",
        "Result: 2/5 tones recognised - SELF-TEST FAILED",
    ]
    # Each tone is stopped before the next, and the buzzer is silent at the end.
    assert tones == [2000, 0, 2500, 0, 3000, 0, 3500, 0, 4000, 0, 0]
    assert mic.calls == ["begin", "end"]


def test_clap_detector_toggles_the_led_and_skips_the_echo(monkeypatch, capsys):
    quiet = (100.0, 300, -50.0, 50.0)
    clap = (3000.0, 20000, -20.0, 80.0)
    echo = (2000.0, 15000, -24.0, 76.0)  # would be a clap after the hold-off
    windows = [quiet] * 5 + [clap] + [echo] * 29 + [clap] + [quiet] * 3
    clock = [0]
    mic = _ScriptedMic(clock, levels=windows)
    code, pins, _ = _run_mic_example(monkeypatch, "clap_detector.py", mic, clock)
    assert code == "end"
    assert mic.window_ms == 10
    assert capsys.readouterr().out.splitlines() == [
        "Clap your hands near the board.",
        "Clap #1  peak 20000  background RMS 100",
        "Clap #2  peak 20000  background RMS 100",
    ]
    assert pins["LED_BLUE"].written == [False, True, False, False]
    assert mic.calls == ["begin", "end"]


def test_frequency_meter_prints_the_note_and_skips_quiet_sounds(monkeypatch, capsys):
    nan = float("nan")
    clock = [0]
    mic = _ScriptedMic(
        clock,
        frequencies=[440.0, 261.63, 450.0, 430.0, nan, 1000.0],
        dbfs=[-30.0, -30.0, -20.0, -25.0, -30.0, -60.0],
    )
    code, _, _ = _run_mic_example(monkeypatch, "frequency_meter.py", mic, clock)
    assert code == "end"
    assert mic.window_ms == 50
    assert capsys.readouterr().out.splitlines() == [
        "Make a sound: whistle, sing or play a note.",
        "440.0 Hz  A4 +0 cents  (-30 dBFS)",
        "261.6 Hz  C4 +0 cents  (-30 dBFS)",
        "450.0 Hz  A4 +39 cents  (-20 dBFS)",
        "430.0 Hz  A4 -40 cents  (-25 dBFS)",
        "(too quiet)",
        "(too quiet)",
    ]
    assert mic.calls == ["begin", "end"]


def _sine(frequency, amplitude, count=320):
    return [round(amplitude * math.sin(2 * math.pi * frequency * n / 16000)) for n in range(count)]


def test_voice_activity_detector_waits_for_four_frames_and_the_hangover(monkeypatch, capsys):
    hiss = _sine(3000, 10)  # quiet, many zero crossings
    voice = _sine(200, 3000)  # loud, 0.025 crossings per sample
    clock = [0]
    mic = _ScriptedMic(clock, frames=[hiss] * 5 + [voice] * 10 + [hiss] * 25)
    code, pins, _ = _run_mic_example(monkeypatch, "voice_activity_detector.py", mic, clock)
    assert code == "end"
    out = capsys.readouterr().out.splitlines()
    # The 4th voice frame ends at 180 ms, the last one at 300 ms; the LED
    # goes off 400 ms later.
    assert out[:2] == ["Speak near the board.", "Voice"]
    assert out[2].startswith("  level -70.")
    assert out[2].endswith("zero crossings 0.37")
    assert out[3:] == ["Silence (spoke for 120 ms)"]
    assert pins["LED_GREEN"].written == [False, True, False, False]
    assert mic.calls == ["begin", "end"]


def _daplink_modules(filename, stored, bridge_id=0x4C, write_error=False):
    """Fake daplink_bridge and daplink_flash modules, and their log.

    filename is the (name, ext) of the file, or None when it was never
    named; stored is the file content (the flash pads it with 0xFF).
    """
    log = {"renamed": [], "written": [], "cleared": 0}
    state = {"filename": filename, "stored": stored}

    class Bridge:
        def __init__(self, i2c):
            pass

        def device_id(self):
            if bridge_id is None:
                raise OSError(19)
            return bridge_id

    class Flash:
        def __init__(self, bridge):
            pass

        def get_filename(self):
            if state["filename"] is None:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
            return state["filename"]

        def set_filename(self, name, ext):
            log["renamed"].append((name, ext))
            state["filename"] = (name, ext)

        def clear_flash(self):
            log["cleared"] += 1
            state["stored"] = b""

        def read_sector(self, sector):
            return (state["stored"] + b"\xff" * 256)[:256]

        def write_line(self, text):
            if write_error:
                raise OSError("DAPLink Flash write error: 0x04")
            log["written"].append(text)
            state["stored"] += text.encode() + b"\n"
            return len(text) + 1

    daplink_bridge = types.ModuleType("daplink_bridge")
    daplink_bridge.DaplinkBridge = Bridge
    bridge_const = types.ModuleType("daplink_bridge.const")
    bridge_const.DAPLINK_BRIDGE_WHO_AM_I_VAL = 0x4C
    daplink_flash = types.ModuleType("daplink_flash")
    daplink_flash.DaplinkFlash = Flash
    modules = {
        "daplink_bridge": daplink_bridge,
        "daplink_bridge.const": bridge_const,
        "daplink_flash": daplink_flash,
    }
    return modules, log


def _run_sound_logger(monkeypatch, filename, stored, button_a=1, **flash):
    """Run sound_logger.py over ten 1 s windows (and a first empty one)."""
    _, rms_to_dbfs = _mic_functions(monkeypatch)

    def window(rms, peak):
        dbfs = rms_to_dbfs(rms)
        return rms, peak, dbfs, dbfs + 100.0

    nan = float("nan")
    windows = [(nan, 0, nan, nan)] + [window(100.0, 500)] * 9 + [window(1000.0, 4000)]
    clock = [0]
    mic = _ScriptedMic(clock, levels=windows)
    modules, log = _daplink_modules(filename, stored, **flash)
    code, pins, _ = _run_mic_example(
        monkeypatch, "sound_logger.py", mic, clock, inputs={"A_BUTTON": button_a}, modules=modules
    )
    leq = rms_to_dbfs(math.sqrt((9 * 100.0**2 + 1000.0**2) / 10)) + 100.0
    loudest = rms_to_dbfs(1000.0) + 100.0
    # Eleven windows of 1 s: the line is written at 11 s.
    line = "11,{:.1f},{:.1f},4000".format(leq, loudest)
    return code, pins, log, mic, line


def test_sound_logger_names_an_unnamed_empty_file_and_writes_the_header(monkeypatch, capsys):
    code, pins, log, mic, line = _run_sound_logger(monkeypatch, None, b"")
    assert code == "end"
    assert mic.window_ms == 1000
    assert log == {
        "renamed": [("SOUND", "CSV")],
        "written": ["seconds,leq_db_spl,max_db_spl,peak", line],
        "cleared": 0,
    }
    assert capsys.readouterr().out.splitlines() == [
        "File: SOUND.CSV",
        "Logging the sound level every 10 s.",
        line,
    ]
    assert pins["LED_BLUE"].written == [False, True, False, False]
    assert mic.calls == ["begin", "end"]


def test_sound_logger_appends_to_a_named_file_without_a_second_header(monkeypatch, capsys):
    stored = b"seconds,leq_db_spl,max_db_spl,peak\n10,45.0,50.0,800\n"
    code, _, log, _, line = _run_sound_logger(monkeypatch, ("BRUIT", "CSV"), stored)
    assert code == "end"
    assert log == {"renamed": [], "written": [line], "cleared": 0}
    assert capsys.readouterr().out.splitlines()[0] == "File: BRUIT.CSV"


def test_sound_logger_erases_the_file_when_button_a_is_held(monkeypatch, capsys):
    stored = b"seconds,leq_db_spl,max_db_spl,peak\n10,45.0,50.0,800\n"
    _, _, log, _, line = _run_sound_logger(monkeypatch, ("SOUND", "CSV"), stored, button_a=0)
    assert log["cleared"] == 1
    assert log["written"] == ["seconds,leq_db_spl,max_db_spl,peak", line]
    assert capsys.readouterr().out.splitlines()[:2] == [
        "File: SOUND.CSV",
        "Button A held: erasing the file...",
    ]


def test_sound_logger_stops_when_the_bridge_does_not_answer(monkeypatch, capsys):
    code, _, log, mic, _ = _run_sound_logger(monkeypatch, None, b"", bridge_id=None)
    assert code is None
    assert capsys.readouterr().out == "DAPLink bridge not found.\n"
    assert log == {"renamed": [], "written": [], "cleared": 0}
    assert mic.calls == []


def test_sound_logger_reports_a_full_file(monkeypatch, capsys):
    stored = b"seconds,leq_db_spl,max_db_spl,peak\n"
    _, pins, _, _, _ = _run_sound_logger(monkeypatch, ("SOUND", "CSV"), stored, write_error=True)
    assert capsys.readouterr().out.splitlines()[-1] == "Write failed (flash full?)."
    assert pins["LED_BLUE"].written == [False, True, False, False]


def test_pads_example_wiring_puts_the_led_between_3v3_and_the_pad():
    doc = ast.get_docstring(
        ast.parse((LIB_DIR / "steami" / "examples" / "pads.py").read_text(encoding="utf-8"))
    )
    assert "3V3" in doc
    assert "open-drain" in doc
    assert "to GND, and" not in doc


# ----- BLE examples (lib/ble: examples only, no driver) -----

BLE_EXAMPLES = LIB_DIR / "ble" / "examples"
ROOM_BEACONS = ("Beacon_M1", "Beacon_M2", "Beacon_M3")


def _ble_definitions(name):
    """The constants and functions of a BLE example, without running it.

    The examples start the radio and asyncio at import: only the top-level
    assignments of constants and the function definitions are executed.
    """
    path = BLE_EXAMPLES / name
    tree = ast.parse(path.read_text(encoding="utf-8"))
    kept = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        or (
            isinstance(node, ast.Assign)
            and all(isinstance(t, ast.Name) and t.id.isupper() for t in node.targets)
        )
    ]
    namespace = {"math": math}
    exec(compile(ast.Module(body=kept, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


def test_ble_receivers_look_for_names_the_beacon_can_advertise():
    # beacon.py advertises STeaMi-Beacon by default, the name rssi_proximity
    # looks for; the room examples look for Beacon_M1..M3, which beacon.py
    # documents as values of BEACON_NAME.
    beacon = _ble_definitions("beacon.py")
    assert _ble_definitions("rssi_proximity.py")["BEACON_NAME"] == beacon["BEACON_NAME"]
    doc = ast.get_docstring(ast.parse((BLE_EXAMPLES / "beacon.py").read_text(encoding="utf-8")))
    for example in ("rssi_mapper.py", "trilateration.py", "indoor_map.py"):
        assert _ble_definitions(example)["BEACON_NAMES"] == ROOM_BEACONS
    for name in ROOM_BEACONS:
        assert '"{}"'.format(name) in doc


def test_ble_room_examples_share_the_arduino_model():
    # Same beacon coordinates and path loss calibration as the Arduino
    # BleTrilateration and BleIndoorMap examples.
    arduino = {
        "BEACON_X": (0.0, 420.0, 330.0),
        "BEACON_Y": (0.0, 0.0, 278.0),
        "RSSI_REF": (-75.0, -75.0, -80.0),
        "PATH_LOSS_N": (3.99, 4.32, 2.66),
        "MAX_DIST_CM": 430.0,
        "MAX_VALID_CM": 550.0,
        "ALPHA": 0.15,
        "MIN_MOVE_CM": 15.0,
        "RSSI_SAMPLES": 8,
    }
    for example in ("trilateration.py", "indoor_map.py"):
        model = _ble_definitions(example)
        assert {name: model[name] for name in arduino} == arduino


@pytest.mark.parametrize("example", ["trilateration.py", "indoor_map.py"])
def test_ble_trilateration_finds_the_point_of_exact_distances(example):
    model = _ble_definitions(example)
    x, y = 200.0, 100.0
    r = [math.hypot(x - bx, y - by) for bx, by in zip(model["BEACON_X"], model["BEACON_Y"])]
    found = model["trilaterate"](*r)
    assert found == pytest.approx((x, y))
    # RSSI_REF is the RSSI at 1 m; a weak signal gives no distance at all.
    assert model["rssi_to_distance"](-75, 0) == pytest.approx(100.0)
    assert model["rssi_to_distance"](-120, 0) is None


def test_ble_rssi_mean_rounds_toward_zero_as_the_arduino_examples():
    # C integer division truncates toward 0: (-60 + -61) / 2 is -60, not -61.
    proximity = _ble_definitions("rssi_proximity.py")
    proximity["rssi_history"] = []  # a list the example creates at run time
    smooth = proximity["smooth_rssi"]
    smooth(-60)
    assert smooth(-61) == -60
    assert proximity["rssi_to_proximity"](-30) == 100
    assert proximity["rssi_to_proximity"](-60) == 50
    assert proximity["rssi_to_proximity"](-95) == 0
    assert proximity["gauge"](50) == "[" + "=" * 9 + ">" + " " * 10 + "]"


def _run_data_logger(monkeypatch, filename, stored, bridge_id=0x4C, write_error=False):
    """Run daplink_flash/examples/data_logger.py for one loop with fakes.

    filename is the (name, ext) the fake flash reports, or None for a file
    that was never named (get_filename() then fails to decode 0xFF bytes).
    stored is the file content: the fake flash pads it with 0xFF, as the
    erased flash reads. bridge_id is the WHO_AM_I answer, or None when the
    bridge does not answer. The first sleep_ms() stops the program, as
    Ctrl-C would. Returns the lines written to the flash and the new name.
    """
    written, renamed = [], []

    class Bridge:
        def __init__(self, i2c):
            pass

        def device_id(self):
            if bridge_id is None:
                raise OSError(19)
            return bridge_id

    class Flash:
        def __init__(self, bridge):
            pass

        def get_filename(self):
            if filename is None:
                raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
            return filename

        def set_filename(self, name, ext):
            renamed.append((name, ext))

        def read(self, length=None):
            return (stored + b"\xff" * length)[:length]

        def write_line(self, text):
            if write_error:
                raise OSError("DAPLink Flash write error: 0x04")
            written.append(text)
            return len(text) + 1

    class ADC:
        def __init__(self, pin):
            pass

        def read_u16(self):
            return 0x8000

    machine = types.ModuleType("machine")
    machine.ADC, machine.I2C, machine.Pin = ADC, lambda bus: object(), lambda name: name
    daplink_bridge = types.ModuleType("daplink_bridge")
    daplink_bridge.DaplinkBridge = Bridge
    bridge_const = types.ModuleType("daplink_bridge.const")
    bridge_const.DAPLINK_BRIDGE_WHO_AM_I_VAL = 0x4C
    daplink_flash = types.ModuleType("daplink_flash")
    daplink_flash.DaplinkFlash = Flash
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.setitem(sys.modules, "daplink_bridge", daplink_bridge)
    monkeypatch.setitem(sys.modules, "daplink_bridge.const", bridge_const)
    monkeypatch.setitem(sys.modules, "daplink_flash", daplink_flash)

    def stop(ms):
        raise KeyboardInterrupt

    monkeypatch.setattr(time, "sleep_ms", stop, raising=False)
    monkeypatch.setattr(time, "ticks_ms", lambda: 0, raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    path = LIB_DIR / "daplink_flash" / "examples" / "data_logger.py"
    code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
    try:
        exec(code, {"__name__": "__main__"})
    except SystemExit:
        pass
    return written, renamed


def test_data_logger_names_an_unnamed_empty_file_and_writes_the_header(monkeypatch, capsys):
    # As the Arduino data_logger sketch: no name yet -> LOG.CSV, an empty
    # file gets the "seconds,light" header, then one line per period.
    written, renamed = _run_data_logger(monkeypatch, None, b"")
    assert renamed == [("LOG", "CSV")]
    assert written == ["seconds,light", "0,512"]
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "Current content (first 0 bytes):"
    assert out[-1] == "Logged: 0,512"
    assert not any(line.startswith("File:") for line in out)


def test_data_logger_keeps_the_name_and_appends_after_the_content(monkeypatch, capsys):
    # The file ends at the first 0xFF: only its bytes are shown, and a file
    # that already has content gets no second header.
    stored = b"seconds,light\n20,363\n"
    written, renamed = _run_data_logger(monkeypatch, ("MESURES", "CSV"), stored)
    assert renamed == []
    assert written == ["0,512"]
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ["File: MESURES.CSV", "Current content (first 21 bytes):"]
    assert out[2:4] == ["seconds,light", "20,363"]


def test_data_logger_stops_when_the_bridge_does_not_answer(monkeypatch, capsys):
    written, renamed = _run_data_logger(monkeypatch, None, b"", bridge_id=None)
    assert (written, renamed) == ([], [])
    assert capsys.readouterr().out == "DAPLink bridge not found.\n"


def test_data_logger_reports_a_full_file(monkeypatch, capsys):
    _run_data_logger(monkeypatch, ("LOG", "CSV"), b"seconds,light\n", write_error=True)
    assert capsys.readouterr().out.splitlines()[-1] == "Write failed (flash full?)."


MAZE_GAME = LIB_DIR / "ism330dl" / "examples" / "maze_game.py"
# Palette indexes of the gc9a01 frame (see test_steami_screen_scaling_mock.py).
FRAME_GRAY, FRAME_LIGHT = 3, 4


@pytest.fixture
def maze_game(monkeypatch):
    """maze_game(size) -> (definitions of maze_game.py, gc9a01 driver).

    The example runs down to its entry point (the game loop is left out) on
    the real steami_screen.Screen, over a size x size gc9a01 frame. The
    ISM330DL is a stub.
    """
    from tests.runner.executor import cleanup_driver, load_driver_mock

    load_driver_mock("steami_screen", None)
    driver, _ = load_driver_mock("gc9a01", None)
    steami_screen = sys.modules["steami_screen"]
    from tests.fake_machine import FakePin, FakeSPI

    def run(size):
        raw = driver.GC9A01(FakeSPI(1), FakePin("dc"), FakePin("cs"), width=size, height=size)

        class Screen(steami_screen.Screen):
            def __init__(self):
                super().__init__(steami_screen.GC9A01Display(raw))

            def begin(self):
                return True

        steami = types.ModuleType("steami")
        steami.Screen = Screen
        ism330dl = types.ModuleType("ism330dl")
        ism330dl.ISM330DL = lambda i2c: None
        monkeypatch.setitem(sys.modules, "steami", steami)
        monkeypatch.setitem(sys.modules, "ism330dl", ism330dl)

        tree = ast.parse(MAZE_GAME.read_text(encoding="utf-8"))
        kept = [
            node
            for node in tree.body
            if not isinstance(node, (ast.Try, ast.Expr))
        ]
        game = {"__name__": "maze_game"}
        exec(compile(ast.Module(body=kept, type_ignores=[]), str(MAZE_GAME), "exec"), game)
        return game, raw

    yield run
    cleanup_driver("gc9a01")
    cleanup_driver("steami_screen")


def _frame_pixels(raw):
    """{(x, y): palette index} of every non-black pixel of the GS4_HMSB frame."""
    out = {}
    row = (raw.width + 1) // 2
    for i, b in enumerate(raw.buffer):
        if b:
            y, x = divmod(i, row)
            if b >> 4:
                out[(2 * x, y)] = b >> 4
            if b & 15:
                out[(2 * x + 1, y)] = b & 15
    return out


@pytest.mark.parametrize("size", [128, 240])
def test_maze_game_score_title_stays_off_the_maze(maze_game, size):
    # render() draws the maze, then the score as the title (GRAY). The title
    # must sit above the top row of walls (LIGHT), not over it, and the whole
    # frame must stay inside the round screen.
    game, raw = maze_game(size)
    random.seed(1)
    maze = game["generate_maze"](game["MAZE_W"], game["MAZE_H"])
    game["render"](maze, game["START_ROW"], game["START_COL"], 123, 44)
    frame = _frame_pixels(raw)
    cell = game["CELL_SIZE"]

    for row in range(game["MAZE_H"]):
        for col in range(game["MAZE_W"]):
            if maze[row][col] != game["WALL"]:
                continue
            x0, y0 = game["cell_to_pixel"](row, col)
            for y in range(y0, y0 + cell):
                for x in range(x0, x0 + cell):
                    assert frame.get((x, y)) == FRAME_LIGHT, (size, row, col, x, y)

    maze_top = game["cell_to_pixel"](0, 0)[1]
    title = [p for p, c in frame.items() if c == FRAME_GRAY and p[1] < maze_top]
    assert title, "the score title is not drawn above the maze"

    r = size // 2 + 1
    c = size // 2
    assert not [p for p in frame if (p[0] - c) ** 2 + (p[1] - c) ** 2 > r * r]


# ----- LIS2MDL examples that calibrate -----

LIS2MDL_EXAMPLES = LIB_DIR / "lis2mdl" / "examples"
LIS2MDL_UNTURNED = "An axis was not turned enough: reset the board and try again."
LIS2MDL_READ_ERROR = "Read error: calibration not changed."
# Example and its message when every axis was turned enough.
LIS2MDL_CALIBRATING_EXAMPLES = [
    ("calibrate_2d.py", "Calibration done."),
    ("compass_display.py", "Calibration done."),
    ("magnet_compass.py", "Calibration complete."),
    ("tilt_compensated_heading.py", "Calibration done."),
]


class _StopExample(Exception):
    """Raised by the fake magnetometer when the example reaches its loop."""


def _run_lis2mdl_example(monkeypatch, name, fields):
    """Run a LIS2MDL example up to its loop; the real calibration reads ``fields``.

    The magnetometer is the real driver with magnetic_field() scripted
    (fields are played in a loop, ``None`` makes every read fail with an
    OSError) and sleep_ms() a no-op; its loop methods stop the example.
    """
    import itertools

    from tests.runner.executor import cleanup_driver, load_driver_mock

    monkeypatch.setattr(time, "sleep_ms", lambda ms: None, raising=False)
    device, _ = load_driver_mock("lis2mdl", None)
    try:
        samples = itertools.cycle(fields or [(0, 0, 0)])

        class FakeLIS2MDL(device.LIS2MDL):
            def __init__(self, i2c):
                self.calibrate_reset()

            def magnetic_field(self):
                if fields is None:
                    raise OSError("LIS2MDL data ready timeout")
                return next(samples)

            def calibrate_quality(self, *args, **kwargs):
                if fields is None:
                    return {
                        "mean_xy": (0.0, 0.0), "mean_z": 0.0, "std_xy": (0.0, 0.0),
                        "std_z": 0.0, "r_mean_xy": 0.0, "r_std_xy": 0.0,
                        "anisotropy_xy": 0.0,
                    }
                return super().calibrate_quality(*args, **kwargs)

            def _write_reg(self, *args):
                pass

            def _read_reg(self, *args):
                return 0

            def _stop(self, *args, **kwargs):
                raise _StopExample

            heading_flat_only = magnitude_ut = heading_with_tilt_compensation = _stop

        class Part:
            def __init__(self, *args):
                pass

            def __getattr__(self, name):
                return lambda *args, **kwargs: None

        class FakeIMU(Part):
            def acceleration_g(self):
                return (0.0, 0.0, -1.0)

        monkeypatch.setattr(sys.modules["lis2mdl"], "LIS2MDL", FakeLIS2MDL)
        monkeypatch.setattr(device, "LIS2MDL", FakeLIS2MDL)
        ism330dl = types.ModuleType("ism330dl")
        ism330dl.ISM330DL = FakeIMU
        steami = types.ModuleType("steami")
        steami.Screen = Part
        monkeypatch.setitem(sys.modules, "ism330dl", ism330dl)
        monkeypatch.setitem(sys.modules, "steami", steami)
        path = LIS2MDL_EXAMPLES / name
        code = compile(path.read_text(encoding="utf-8"), str(path), "exec")
        with pytest.raises(_StopExample):
            exec(code, {"__name__": "__main__"})
    finally:
        cleanup_driver("lis2mdl")


@pytest.mark.parametrize(("name", "done"), LIS2MDL_CALIBRATING_EXAMPLES)
def test_lis2mdl_example_says_when_an_axis_was_not_turned_enough(
    monkeypatch, capsys, name, done
):
    # A board left still: every range is 0, as calibrate() of the steami
    # layer, the example must not claim a calibration (same message as the
    # Arduino examples).
    _run_lis2mdl_example(monkeypatch, name, [(400, -300, 200)])
    out = capsys.readouterr().out
    assert LIS2MDL_UNTURNED in out
    assert done not in out


@pytest.mark.parametrize(("name", "done"), LIS2MDL_CALIBRATING_EXAMPLES)
def test_lis2mdl_example_says_done_when_every_axis_was_turned(monkeypatch, capsys, name, done):
    # A range of 600 LSB on each axis, over the 200 LSB of unturned_axis().
    _run_lis2mdl_example(monkeypatch, name, [(300, 300, 300), (-300, -300, -300)])
    out = capsys.readouterr().out
    assert done in out
    assert LIS2MDL_UNTURNED not in out


@pytest.mark.parametrize(("name", "done"), LIS2MDL_CALIBRATING_EXAMPLES)
def test_lis2mdl_example_says_when_a_calibration_read_failed(monkeypatch, capsys, name, done):
    # A failed read keeps the previous calibration: same message as the
    # Arduino examples, and no claim of a calibration.
    _run_lis2mdl_example(monkeypatch, name, None)
    out = capsys.readouterr().out
    assert LIS2MDL_READ_ERROR in out
    assert done not in out
    assert LIS2MDL_UNTURNED not in out


def test_lis2mdl_calibrating_examples_are_all_checked():
    # Every lis2mdl example that runs a min/max calibration is in the list.
    calibrating = sorted(
        path.name
        for path in LIS2MDL_EXAMPLES.glob("*.py")
        if "calibrate_minmax_" in path.read_text(encoding="utf-8")
    )
    assert calibrating == [name for name, _ in LIS2MDL_CALIBRATING_EXAMPLES]
