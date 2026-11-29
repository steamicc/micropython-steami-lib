"""Runs the interactive microphone check (tests/interactive/steami_microphone.py) on the fakes.

The script runs over the real steami and im34dt05 packages of lib/, the fake
_im34dt05 C module (tests/fake_machine/im34dt05_cmod.py) and the fake board of
ButtonsRig. A fake clock drives both: each ms it moves the buttons timeline
and lets the fake module publish a level window when one is due. A simulated
person does what each prompt asks as soon as the screen shows "À vous !":
silence, a loud sound for step 3, ten taps on A for step 7. Only a person
runs the script on a board; this keeps it free of mistakes.
"""

import gc
import math
import os
import re
import sys
import time
import types
from pathlib import Path

import pytest

from tests.fake_machine.im34dt05_cmod import FakeIm34dt05
from tests.test_steami_functions_mock import (  # noqa: F401 (fixtures)
    ButtonsRig,
    board_module,
    steami,
)

ROOT = Path(__file__).parent.parent
SCRIPT = Path(__file__).parent / "interactive" / "steami_microphone.py"

QUIET_DB = 42.0  # the room, in dB SPL, inside the 30 to 50 dB SPL of step 2
LOUD_DB = 85.0  # a voice or claps close to the board
TONE_DB = 80.0
LOUD_MS_PLUS = 5300  # the loud sound lasts the 5 s of step 3, and a little more
HEAP_FREE = 80000
DRIVER_HEAP = 6600
CPU_HZ = 64000000

DMA2_CCR1 = 0x40020408
NVIC_ISER1 = 0xE000E104
NVIC_IPR_55 = 0xE000E437


def mean_square_for(db_spl, volume=5):
    """The mean square whose level reads db_spl at this volume (no offset)."""
    dbfs = db_spl + 20 * math.log10(2 * volume) - 120
    rms = 32768 * 10 ** (dbfs / 20) / math.sqrt(2)
    return rms * rms


class LiveMic(FakeIm34dt05):
    """The fake C module, publishing a level window of the room each time one is due.

    ``room_db`` is the sound of the room in dB SPL. A clock change
    (machine.freq) stops the stream until the next start. ``ccr1`` forces
    the EN bit seen in DMA2_Channel1 CCR (None: EN follows the stream).
    """

    def __init__(self, has_diag=False):
        super().__init__(has_diag)
        self.room_db = QUIET_DB
        self.since_window = 0
        self.ccr1 = None
        self.stats_value = (2048, 6992, 17219)  # H1, ISR chain in RAM at 64 MHz

    def _restart(self):
        super()._restart()
        self.alive_value = True
        self.since_window = 0

    def tick(self, ms):
        super().tick(ms)
        if not (self.is_running and self.alive_value) or self.volume_value == 0:
            return
        self.since_window += ms
        window_ms = self.window_value // 16
        while self.since_window >= window_ms:
            self.since_window -= window_ms
            ms2 = mean_square_for(self.room_db, self.volume_value)
            self.windows.append((ms2, min(32767, int(3 * math.sqrt(ms2)))))
            self.publish()

    def _diag_reset_stats(self):
        self._log("reset_stats")  # the fake keeps the figures it was given


class Mem:
    """machine.mem8 / mem32: the NVIC and DMA2 registers the script reads."""

    def __init__(self, mic):
        self.mic = mic

    def __getitem__(self, addr):
        mic = self.mic
        if addr == NVIC_IPR_55:
            return 5 << 4
        if addr == DMA2_CCR1:
            return mic.ccr1 if mic.ccr1 is not None else int(mic.is_running)
        if addr == NVIC_ISER1:
            return 1 << 23 if mic.is_running else 0
        return 0


class Zone:
    """The DAPLink config zone, as DaplinkBridge gives it."""

    def __init__(self, content=b'{"rev":131}'):
        self.content = content
        self.writes = []

    def has_config_zone(self):
        return True

    def read_config(self):
        return self.content

    def clear_config(self):
        self.content = b""

    def write_config(self, data, offset=0):
        if isinstance(data, str):
            data = data.encode()
        self.writes.append(bytes(data))
        self.content = self.content[:offset] + bytes(data)


class Person:
    """Does what the step on the screen asks, as soon as it shows "À vous !"."""

    def __init__(self, rig, mic, drop_in_step=None):
        self.rig = rig
        self.mic = mic
        self.drop_in_step = drop_in_step
        self.title = ""
        self.word = None
        self.log = []  # what the screen showed: ("value", n) and ("text", word)

    def step(self):
        return int(self.title.split()[1].split("/")[0])

    def act(self, l1):
        step = self.step()
        rig, mic = self.rig, self.mic
        if step == 3 and l1 == "Parlez fort":
            mic.room_db = LOUD_DB
            rig.at(LOUD_MS_PLUS, lambda: setattr(mic, "room_db", QUIET_DB))
        elif step == 7:
            for k in range(10):
                rig.tap_at(rig.now + 300 + k * 900, "A", 80)
        if step == self.drop_in_step:
            rig.at(500, lambda: setattr(mic, "dropped_count", mic.dropped_count + 1))


def make_screen(person):
    class Screen:
        def begin(self):
            return True

        def title(self, text, *args, **kwargs):
            person.title = text

        def value(self, n, *args, **kwargs):
            person.log.append(("value", n))

        def text(self, text, *args, **kwargs):
            person.word = text
            person.log.append(("text", text))

        def subtitle(self, *lines, **kwargs):
            person.lines = lines
            person.log.append(("lines", lines))

        def show(self):
            if person.word == "À vous !":
                person.word = None
                person.act(person.lines[0] if person.lines else None)

        def clear(self):
            person.word = None
            person.lines = ()

        def __getattr__(self, name):
            return lambda *args, **kwargs: None

    return Screen


class FakeFile:
    def __init__(self, clock):
        self.clock = clock
        self.size = 0

    def write(self, data):
        self.clock(1)  # the file system copies the chunk
        self.size += len(data)
        return len(data)

    def close(self):
        self.clock(30)  # the flash erase and write of the close


def _forget_im34dt05():
    for name in list(sys.modules):
        if name == "im34dt05" or name.startswith("im34dt05."):
            del sys.modules[name]


class Run:
    """One run of the script: its output and the fakes it ran on."""

    def __init__(self, out, mic, rig, person, zone, files, removed):
        self.out = out
        self.mic = mic
        self.rig = rig
        self.person = person
        self.zone = zone
        self.files = files
        self.removed = removed

    def status(self, step):
        """PASS, FAIL or SKIP: the line that ends the step."""
        m = re.search(r"^Step {}: (PASS|FAIL|SKIP)\b".format(step), self.out, re.M)
        return m.group(1) if m else None


def run_script(steami, monkeypatch, capsys, step, mic=None, drop_in_step=None):  # noqa: F811
    mic = mic or LiveMic()
    monkeypatch.setitem(sys.modules, "_im34dt05", mic)
    monkeypatch.syspath_prepend(str(ROOT / "lib" / "im34dt05"))
    _forget_im34dt05()
    import daplink_bridge.device

    zone = Zone()
    monkeypatch.setattr(daplink_bridge.device, "DaplinkBridge", lambda *a, **k: zone)
    rig = ButtonsRig(steami, monkeypatch, config=None)
    person = Person(rig, mic, drop_in_step)

    def advance(ms):
        for _ in range(max(0, int(ms))):
            rig.advance(1)
            mic.tick(1)

    import steami as package

    stub = types.ModuleType("steami_screen")
    stub.Screen = object
    for color in ("GREEN", "LIGHT", "RED", "WHITE", "YELLOW"):
        setattr(stub, color, color)
    monkeypatch.setitem(sys.modules, "steami_screen", stub)
    monkeypatch.setattr(package, "Screen", make_screen(person), raising=False)

    def tone(frequency, duration_ms=0):
        mic.frequency_value = (frequency * 1.002, mean_square_for(TONE_DB))

    def no_tone():
        mic.frequency_value = (1000.0, mean_square_for(QUIET_DB))

    monkeypatch.setattr(package, "tone", tone, raising=False)
    monkeypatch.setattr(package, "no_tone", no_tone, raising=False)
    no_tone()

    machine = sys.modules["machine"]
    freq = [CPU_HZ]

    def machine_freq(hz=None):
        if hz is None:
            return (freq[0], freq[0], freq[0] // 2, freq[0] // 2)
        freq[0] = hz
        mic.alive_value = False  # the PDM stream stops after a clock change
        return None

    monkeypatch.setattr(machine, "mem8", Mem(mic), raising=False)
    monkeypatch.setattr(machine, "mem32", Mem(mic), raising=False)
    monkeypatch.setattr(machine, "freq", machine_freq, raising=False)
    monkeypatch.setattr(machine, "I2C", lambda *a, **k: rig.board.bus, raising=False)
    import steami.buttons as buttons_module

    monkeypatch.setattr(machine, "Pin", buttons_module.Pin)
    bluetooth = types.ModuleType("bluetooth")

    class BLE:
        def active(self, on=None):
            return True

        def gap_advertise(self, interval_us, adv_data=None, connectable=True):
            return None

    bluetooth.BLE = BLE
    monkeypatch.setitem(sys.modules, "bluetooth", bluetooth)
    monkeypatch.setattr(time, "ticks_ms", lambda: rig.now)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b)
    monkeypatch.setattr(time, "sleep_ms", advance)
    monkeypatch.setattr(sys, "print_exception", print, raising=False)
    monkeypatch.setattr(
        gc, "mem_free", lambda: HEAP_FREE - (DRIVER_HEAP if mic.allocated else 0), raising=False
    )
    files = []
    removed = []

    def fake_open(path, mode="r"):
        f = FakeFile(advance)
        files.append((path, mode, f))
        return f

    monkeypatch.setattr(os, "remove", removed.append)
    monkeypatch.setattr(os, "sync", lambda: None, raising=False)
    code = compile(SCRIPT.read_text(encoding="utf-8"), str(SCRIPT), "exec")
    try:
        exec(code, {"__name__": "__main__", "STEP": step, "open": fake_open})  # noqa: S102
    finally:
        _forget_im34dt05()
    return Run(capsys.readouterr().out, mic, rig, person, zone, files, removed)


@pytest.mark.parametrize("step", range(1, 13))
def test_mock_every_step_passes(steami, monkeypatch, capsys, step):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, step)
    expected = "SKIP" if step == 5 else "PASS"  # step 5: a firmware without IM34DT05_DIAG
    assert run.status(step) == expected, run.out
    assert "0 failed" in run.out, run.out


def test_mock_full_run_skips_step_12(steami, monkeypatch, capsys):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, 0)
    for step in range(1, 12):
        assert run.status(step) == ("SKIP" if step == 5 else "PASS"), run.out
    assert "=== Step 12/12" not in run.out
    assert "10 passed, 0 failed, 1 skipped" in run.out, run.out
    assert run.out.rstrip().endswith("Relancer avec STEP=12 pour finir le test du soft reset")
    assert run.mic.is_running  # step 11 leaves the microphone running for the soft reset
    assert run.zone.content == b'{"rev":131}'  # step 10 wrote the zone back
    assert [path for path, _, _ in run.files] == ["/flash/mic_check.bin"]
    assert run.files[0][2].size == 32768
    assert run.removed == ["/flash/mic_check.bin"]


def test_mock_step_fails_on_drop(steami, monkeypatch, capsys):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, 2, drop_in_step=2)
    assert run.status(2) == "FAIL", run.out
    assert "1 DMA turns missed (dropped())" in run.out, run.out
    assert "1 failed" in run.out


def test_mock_step_12_fails_when_channel_on(steami, monkeypatch, capsys):  # noqa: F811
    mic = LiveMic()
    mic.ccr1 = 1  # the soft reset left DMA2_Channel1 enabled
    run = run_script(steami, monkeypatch, capsys, 12, mic=mic)
    assert run.status(12) == "FAIL", run.out
    assert "EN 1" in run.out


def test_mock_step_10_writes_the_zone_back(steami, monkeypatch, capsys):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, 10)
    assert run.status(10) == "PASS", run.out
    assert any(b'"mi":{"o":3.0}' in w for w in run.zone.writes), run.zone.writes
    assert run.zone.content == b'{"rev":131}'
    assert "shift 3.0 dB" in run.out, run.out


@pytest.mark.parametrize(
    ("average", "status"),
    [(6992, "PASS"), (12000, "FAIL")],  # 10.9 % and 18.8 % of 64 000 cycles per ms
)
def test_mock_step_5_load_with_diag(steami, monkeypatch, capsys, average, status):  # noqa: F811
    mic = LiveMic(has_diag=True)
    mic.stats_value = (2048, average, 17219)
    run = run_script(steami, monkeypatch, capsys, 5, mic=mic)
    assert run.status(5) == status, run.out
    assert "at most 17 %" in run.out


def test_mock_prompts_are_french_and_counted(steami, monkeypatch, capsys):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, 0)
    log = run.person.log
    prompts = [i for i, item in enumerate(log) if item == ("text", "À vous !")]
    assert len(prompts) == 5  # steps 2, 3, 6, 7 and 10
    previous = 0
    for i in prompts:
        counted = [v for kind, v in log[previous:i] if kind == "value"]
        assert counted[-3:] == [3, 2, 1], log[previous : i + 1]
        previous = i + 1
    words = {v for kind, v in log if kind == "text"}
    assert {"Attendez", "Écoutez", "OK", "Fin"} <= words
    assert "Écart" not in words
    lines = {v for kind, v in log if kind == "lines"}
    assert ("Parlez fort", "ou tapez dans les mains") in lines
    assert ("Silence", "pendant 5 s") in lines


def test_mock_no_led(steami, monkeypatch, capsys):  # noqa: F811
    run = run_script(steami, monkeypatch, capsys, 0)
    assert not [name for name in run.rig.pins if "LED" in str(name)]
    assert "LED" not in SCRIPT.read_text(encoding="utf-8").replace("No LED", "")
