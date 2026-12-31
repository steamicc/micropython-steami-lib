"""Interactive check of the IMP34DT05 microphone on a STeaMi V1c (spec 11.4, plus D4).

REQUIRES A HUMAN for steps 3 (speak loudly or clap) and 7 (presses on A);
the other steps need a quiet room only. Each step prints its instruction to
the serial output and shows it, in French, on the screen; a step that asks
for something starts with a 3-2-1 countdown, then "À vous !". No LED is lit.
Each step ends with one line "Step n: PASS" (or FAIL, or SKIP), then a
summary comes. The run
takes about two minutes.

It runs on the steami, im34dt05 and steami_config modules frozen in the
firmware, so flash a firmware built from the code under test first:

    make test-interactive-microphone PORT=/dev/ttyACM0            # steps 1 to 11
    make test-interactive-microphone PORT=/dev/ttyACM0 STEP=12    # right after
    make test-interactive-microphone PORT=/dev/ttyACM0 STEP=4     # one step alone

(that is: python -m mpremote connect PORT soft-reset exec "STEP = 4"
run tests/interactive/steami_microphone.py). MOUNT=1 mounts lib/ and runs
the sources of this checkout instead; the board then compiles them, and the
heap left has no block for the screen frame (E31): the instructions are on
the serial output only.

The screen starts first, as soon as the board is known, before the
microphone and the buttons are imported: its frame takes 28 800 bytes in one
block.

- Step 1: begin() is True, the slot is 0 or 1, begin() lasts less than
  60 ms, and DMA2_Channel1 (IRQ 55) sits at NVIC priority 5.
- Step 2: silence for 5 s: every read() between SILENCE_MIN_DB and
  SILENCE_MAX_DB, no NAN, overruns() and dropped() unchanged. The mean, min
  and max are printed, so that a noisy room can be told from a fault.
- Step 3: loud voice or claps for 5 s: the loudest peak() is more than
  20 dB above the peaks of the silence, and level_ready() is seen for every
  window.
- Step 4: the buzzer at 2 000, 3 000 and 4 000 Hz: frequency() within 1 %.
- Step 5: conversion_stats(): the conversion takes at most MAX_LOAD_PERCENT
  of the CPU on average. Skipped on a firmware built without IM34DT05_DIAG.
- Step 6: silence while a 32 KB file is written to the flash and closed:
  dropped() unchanged, no click: no 10 ms window whose peak is both more
  than 10 dB above the mean peak of the silence and more than 6 dB above its
  largest peak (a noisy room alone must not make a click). The peaks are
  taken on the samples, 160 at a time, so that a window the loop did not
  see in time is judged too; a level window of 4 s of the module holds the
  whole write and judges the samples the ring could not keep while the
  flash blocked the loop.
- Step 7: BLE advertising, the screen redrawn at every turn of the loop and
  ten presses on A for 10 s: no NAN, no DMA turn lost, no press missed.
- Step 8: machine.freq() to 32 MHz and back to 64 MHz: read() gives a
  number after the automatic relaunch. Then power_off() through
  Steami.imp34dt05(): read() is NAN and does not restart the driver.
- Step 9: gc.mem_free() before and after begin(): the heap taken while the
  microphone runs (about 7 300 bytes).
- Step 10: the stored offset (D4): "mi": {"o": 3.0} in the config zone,
  Steami.end(), a new Microphone: the offset that the driver adds to the
  level moves by 3 +/- 0.5 dB. It is measured on each window as the dB SPL
  less the dB SPL of the dBFS of the same window, so the noise of the room
  cancels out; the two silence means are printed. The zone is written back
  as it was.
- Step 11: soft reset, part A (the last step of a full run): the
  microphone runs, DMA2_Channel1 is enabled (CCR EN) and IRQ 55 is enabled
  in the NVIC. The program ends with the microphone running.
- Step 12: soft reset, part B (STEP=12 only, run right after step 11):
  the soft-reset command at the start of the run is the reset under test.
  DMA2_Channel1 was found stopped before anything started; begin() works
  again, the DMA writes nothing outside its buffers, and end() gives the
  heap back.

overruns() counts the samples lost because the sample ring (64 ms) was full.
A loop that reads only the level never empties it, so every loop below calls
clear() at each turn, as a program that also records would read the
samples; step 6 reads them (readinto()) to judge them. A turn longer than
the ring (a flash write, a screen redraw) fills it whatever the capture
does: steps 6 and 7 judge overruns() only when no
turn lasted that long, and dropped() (DMA turns the interrupt missed) always.
"""

import gc
import math
import os
import sys
from array import array
from time import sleep_ms, ticks_diff, ticks_ms

import machine

if "remote" in os.listdir("/"):  # make test-interactive-microphone MOUNT=1
    # The sources of this checkout first; '' (the mounted lib/) would make a
    # bare driver folder hide the frozen package of the same name.
    for entry in ("", ".", "/remote"):
        while entry in sys.path:
            sys.path.remove(entry)
    sys.path.insert(0, "/remote/steami_config")
    sys.path.insert(0, "/remote/im34dt05")
    sys.path.insert(0, "/remote/steami")

from steami import Screen, Steami
from steami.version import VERSION
from steami_screen import GREEN, LIGHT, RED, WHITE, YELLOW

MOUNTED = "/remote/steami" in sys.path

# Read before anything starts: step 12 checks what the soft reset left.
DMA2_CCR1 = 0x40020408  # DMA2_Channel1 CCR, bit 0 EN
CCR1_AT_START = machine.mem32[DMA2_CCR1]

# The screen first (E31): the GC9A01 takes its frame (28 800 bytes) and its
# strip (7 680 bytes) each in one block, so it starts as soon as the board is
# known, before the microphone, the buttons and their modules are imported.
print("[steami_microphone] Board:", Steami.begin())
print(
    "[steami_microphone] Modules: {} (steami {})".format(
        "lib/ mounted" if MOUNTED else "frozen", VERSION
    )
)
screen = Screen()
gc.collect()
if not screen.begin():
    print(
        "  NOTICE: no screen ({}): the instructions are on the serial output only{}".format(
            screen.error(),
            "; with lib/ mounted the board compiles the sources: run without MOUNT=1"
            if MOUNTED
            else "",
        )
    )

from im34dt05 import db_spl_from_dbfs  # noqa: E402 (after the screen)
from steami import Buttons, Chip, Microphone, no_tone, tone  # noqa: E402 (after the screen)

STEP = globals().get("STEP", 0)  # 0: steps 1 to 11 (step 12 runs only alone)

STEPS = 12
SOFT_RESET_STEP = 12

# Silence bounds of step 2, in dB SPL. The lower bound catches a dead or deaf
# microphone. The spec's 50 dB upper bound assumes a silent room; a quiet room
# with a computer running reads 51 to 58 dB SPL on the V1c, so the bound is 60,
# as in the Arduino check (arduino-steami-lib#377). The step prints the mean,
# min and max it measured.
SILENCE_MIN_DB = 30
SILENCE_MAX_DB = 60

BEGIN_LIMIT_MS = 60
SILENCE_MS = 5000
SILENCE_REF_MS = 2000  # step 3 alone: a short silence first
LOUD_MS = 5000
LOUD_MARGIN_DB = 20
TONES = (2000, 3000, 4000)
TONE_TOLERANCE = 0.01
MAX_LOAD_PERCENT = 17  # ceil(10.9 x 1.5): load measured on the V1c, ISR in RAM, 64 MHz
LOAD_MS = 2000
WRITE_PATH = "/flash/mic_check.bin"  # the internal flash, not the mounted lib/
FILE_BYTES = 32768
CHUNK_BYTES = 512
WRITE_WINDOW_MS = 10
SAMPLES_PER_MS = 16
SLICE_SAMPLES = WRITE_WINDOW_MS * SAMPLES_PER_MS  # 160 samples: one 10 ms window
WRITE_REF_MS = 1000
# A click is above both: the mean peak of the silence + 10 dB, and its largest
# peak + 6 dB. In a noisy room the slices of the silence spread: on the V1c
# (H2B) they peaked at -44.2 dBFS on average and -35.7 at most, and the write
# reached -34.1 without any click (H1 measured none).
WRITE_MARGIN_DB = 10
WRITE_MAX_MARGIN_DB = 6
# A level window of the module covering the whole write, even what the ring
# could not keep: its peak is the largest sample of every 10 ms window in it.
GUARD_WINDOW_MS = 4000  # the longest window the driver takes
GUARD_MARGIN_MS = 200  # waiting for the guard window: its length and this
LEVEL_WINDOW_MS = 100
# Longest turn that cannot fill the ring: 64 ms less two DMA halves of 4 ms.
RING_SAFE_MS = 56
COEXIST_MS = 10000
COEXIST_TURN_MS = 50
TAPS = 10
CPU_HZ = 64000000
SLOW_HZ = 32000000
OFFSET_MEASURE_MS = 3000
STORED_OFFSET_DB = 3.0
OFFSET_TOLERANCE_DB = 0.5
HEAP_EXPECTED = 7300
GUARD_BYTES = 2048
CAPTURE_MS = 200
HEAP_TOLERANCE = 1024
RESULT_MS = 2000
FLOOR_DB = -120
NAN = float("nan")

# STM32WB55 registers (RM0434, stm32wb55xx.h); DMA2_CCR1 is at the top.
DMA2_CHANNEL1_IRQN = 55
NVIC_IPR = 0xE000E400  # one byte per IRQ
NVIC_ISER1 = 0xE000E104  # IRQs 32 to 63
NVIC_PRIO_BITS = 4
IRQ_PRIORITY = 5

step = 0
results = []  # (step, name, status, failures)
failures = []
SILENCE_PEAK_DB = [None]  # mean peak of the silence of step 2, for step 3
SOFT_RESET_PENDING = [False]


class StepFailed(Exception):
    """The step cannot go on."""


class StepSkipped(Exception):
    """The step does not apply to this firmware."""


def check(ok, message):
    if not ok:
        failures.append(message)
        print("  FAIL:", message)


# --- Screen: the French instructions ---


def head():
    return "Épreuve {}/{}".format(step, STEPS)


def show(word, l1, l2=None, color=LIGHT):
    screen.clear()
    screen.title(head())
    screen.text(word, "CENTER", color, 2)
    screen.subtitle(*[line for line in (l1, l2) if line], color=WHITE)
    screen.show()


def prompt(text, l1, l2):
    print(text)
    for n in (3, 2, 1):
        t0 = ticks_ms()
        screen.clear()
        screen.title(head())
        screen.value(n, color=YELLOW, scale=3)
        screen.subtitle(l1, l2, color=LIGHT)
        screen.show()
        wait_rest(t0, 1000)
    show("À vous !", l1, l2, GREEN)


def wait_rest(turn, period):
    spent = ticks_diff(ticks_ms(), turn)
    if spent < period:
        sleep_ms(period - spent)


def result(good, l1, l2):
    show("OK" if good else "Écart", l1, l2, GREEN if good else RED)
    sleep_ms(RESULT_MS)


# --- Levels ---


def peak_db(peak):
    """The peak of a window in dB below full scale, never below -120."""
    if peak <= 0:
        return FLOOR_DB
    return max(FLOOR_DB, 20 * math.log10(peak / 32768))


def fmt(v):
    return "nan" if math.isnan(v) else "{:.1f}".format(v)


class Levels:
    """The windows a loop sees through level_ready(), and what was lost meanwhile.

    poll() empties the sample ring at each call (see the module docstring).
    """

    def __init__(self, mic, drv):
        self.mic = mic
        self.drv = drv
        self.windows = 0
        self.nans = 0
        self.numbers = 0
        self.min_db = float("inf")
        self.max_db = float("-inf")
        self.sum_db = 0.0
        self.sum_peak_db = 0.0
        self.max_peak_db = FLOOR_DB
        self.last_db = NAN
        self.longest_ms = 0  # longest time between two calls of poll()
        self.overruns = 0
        self.dropped = 0
        self.elapsed_ms = 0
        drv.clear()
        self._overruns = drv.overruns()
        self._dropped = drv.dropped()
        self.start = self._last = ticks_ms()

    def poll(self):
        """Empty the ring, then read the window that completed, if any. True when one did."""
        now = ticks_ms()
        self.longest_ms = max(self.longest_ms, ticks_diff(now, self._last))
        self._last = now
        self.drv.clear()
        if not self.mic.level_ready():
            return False
        db = self.mic.read()
        pdb = peak_db(self.mic.peak())
        self.windows += 1
        self.last_db = db
        self.sum_peak_db += pdb
        self.max_peak_db = max(self.max_peak_db, pdb)
        if math.isnan(db):
            self.nans += 1
        else:
            self.numbers += 1
            self.sum_db += db
            self.min_db = min(self.min_db, db)
            self.max_db = max(self.max_db, db)
        return True

    def finish(self):
        self.elapsed_ms = ticks_diff(ticks_ms(), self.start)
        self.overruns = self.drv.overruns() - self._overruns
        self.dropped = self.drv.dropped() - self._dropped
        return self

    def mean_db(self):
        return self.sum_db / self.numbers if self.numbers else NAN

    def mean_peak_db(self):
        return self.sum_peak_db / self.windows if self.windows else NAN

    def describe(self, what):
        print(
            "  {}: {} windows in {} ms, {} NAN, read() min {} max {} mean {} dB SPL, "
            "peak mean {} max {} dBFS, overruns() +{}, dropped() +{}, longest turn {} ms".format(
                what,
                self.windows,
                self.elapsed_ms,
                self.nans,
                fmt(self.min_db) if self.numbers else "nan",
                fmt(self.max_db) if self.numbers else "nan",
                fmt(self.mean_db()),
                fmt(self.mean_peak_db()),
                fmt(self.max_peak_db),
                self.overruns,
                self.dropped,
                self.longest_ms,
            )
        )


def run_levels(mic, drv, ms):
    """Every window completed in ms, the ring emptied at each turn."""
    r = Levels(mic, drv)
    while ticks_diff(ticks_ms(), r.start) < ms:
        if not r.poll():
            sleep_ms(1)
    return r.finish()


class Slices:
    """Every sample the ring delivers, judged by slices of 10 ms (160 samples).

    poll() reads the waiting samples instead of dropping them: a turn of the
    loop shorter than the ring (64 ms) loses none, and overruns() counts the
    samples a longer turn could not get, which are not examined here.
    """

    def __init__(self, drv, limit_db=None):
        self.drv = drv
        self.limit_db = limit_db
        self.buf = array("h", [0] * SLICE_SAMPLES)
        self.slices = 0
        self.samples = 0
        self.sum_peak_db = 0.0
        self.max_peak_db = FLOOR_DB
        self.above = 0  # slices whose peak is above limit_db
        self.longest_ms = 0  # longest time between two calls of poll()
        self.overruns = 0
        self.dropped = 0
        self.elapsed_ms = 0
        drv.clear()
        self._overruns = drv.overruns()
        self._dropped = drv.dropped()
        self.start = self._last = ticks_ms()

    def poll(self):
        """Judge every whole slice waiting in the ring. True when there was one."""
        now = ticks_ms()
        self.longest_ms = max(self.longest_ms, ticks_diff(now, self._last))
        self._last = now
        drv, buf = self.drv, self.buf
        seen = False
        while drv.available() >= SLICE_SAMPLES:
            self.samples += drv.readinto(buf)
            high, low = max(buf), -min(buf)
            pdb = peak_db(high if high > low else low)
            self.slices += 1
            self.sum_peak_db += pdb
            self.max_peak_db = max(self.max_peak_db, pdb)
            if self.limit_db is not None and pdb > self.limit_db:
                self.above += 1
            seen = True
        return seen

    def finish(self):
        self.elapsed_ms = ticks_diff(ticks_ms(), self.start)
        self.overruns = self.drv.overruns() - self._overruns
        self.dropped = self.drv.dropped() - self._dropped
        return self

    def mean_peak_db(self):
        return self.sum_peak_db / self.slices if self.slices else NAN

    def describe(self, what):
        print(
            "  {}: {} slices of 10 ms ({} samples) in {} ms, peak mean {} max {} dBFS, "
            "overruns() +{}, dropped() +{}, longest turn {} ms".format(
                what,
                self.slices,
                self.samples,
                self.elapsed_ms,
                fmt(self.mean_peak_db()),
                fmt(self.max_peak_db),
                self.overruns,
                self.dropped,
                self.longest_ms,
            )
        )


def run_slices(drv, ms):
    """Every slice of 10 ms delivered in ms."""
    r = Slices(drv)
    while ticks_diff(ticks_ms(), r.start) < ms:
        if not r.poll():
            sleep_ms(1)
    return r.finish()


def check_overruns(r):
    """overruns() unchanged, judged only when no turn could fill the ring."""
    if r.longest_ms < RING_SAFE_MS:
        check(r.overruns == 0, "{} samples lost (overruns())".format(r.overruns))
    else:
        print(
            "  overruns() +{} not judged: a turn of the loop lasted {} ms, longer than the "
            "ring can hold".format(r.overruns, r.longest_ms)
        )


def started():
    """A started Microphone and the shared driver."""
    mic = Microphone()
    if not mic.begin():
        raise StepFailed("Microphone.begin() is False ({})".format(mic.error()))
    drv = Steami.imp34dt05()
    if drv is None:
        raise StepFailed("Steami.imp34dt05() gave no driver")
    return mic, drv


def cpu_hz():
    f = machine.freq()
    return f[0] if isinstance(f, tuple) else f


def median(values):
    """The median of the values that are not NAN; NAN when none is."""
    numbers = sorted(v for v in values if not math.isnan(v))
    return numbers[len(numbers) // 2] if numbers else NAN


# --- Reference: the taps on A seen by a 1 kHz timer on its pin ---
#
# As in steami_buttons.py: a 10 ms stable level changes the state; a change
# to pressed counts a tap. Independent of Buttons and of the EXTI. Hard IRQ:
# no allocation.

_ref = [False, 0, False, 0]  # raw level, stable samples, state, taps
_ref_pin = None
_ref_timer = None


def _ref_sample(_timer):
    r = _ref
    down = _ref_pin.value() == 0
    if down != r[0]:
        r[0] = down
        r[1] = 0
    elif r[1] < 10:
        r[1] += 1
    elif down != r[2]:
        r[2] = down
        if down:
            r[3] += 1


def ref_start(name):
    global _ref_pin, _ref_timer
    _ref_pin = machine.Pin(name)
    down = _ref_pin.value() == 0
    _ref[0] = _ref[2] = down
    _ref[1] = 10
    _ref[3] = 0
    try:
        import pyb  # stm32 port only

        _ref_timer = pyb.Timer(2, freq=1000, callback=_ref_sample)
    except Exception as e:
        _ref_timer = None
        print("  1 kHz reference not available:", e)


def ref_stop():
    if _ref_timer is None:
        return None
    _ref_timer.deinit()
    return _ref[3]


# --- BLE advertising ---


def ble_start():
    try:
        import bluetooth

        ble = bluetooth.BLE()
        ble.active(True)
        name = b"STeaMi-Micro"
        adv = b"\x02\x01\x06" + bytes((len(name) + 1, 0x09)) + name
        ble.gap_advertise(100000, adv_data=adv, connectable=False)  # every 100 ms
        return ble
    except Exception as e:
        print("  BLE advertising failed:", e)
        return None


def ble_stop(ble):
    if ble is None:
        return
    try:
        ble.gap_advertise(None)
        ble.active(False)
    except Exception as e:
        print("  BLE stop failed:", e)


# --- Steps ---


def step_begin():
    show("Attendez", "Démarrage du micro")
    mic = Microphone()
    t0 = ticks_ms()
    ok = mic.begin()
    ms = ticks_diff(ticks_ms(), t0)
    drv = Steami.imp34dt05()
    slot = drv.slot() if drv is not None else None
    # The IPR byte holds the priority in its top __NVIC_PRIO_BITS bits.
    priority = machine.mem8[NVIC_IPR + DMA2_CHANNEL1_IRQN] >> NVIC_PRIO_BITS
    print(
        "  begin() {} in {} ms, slot {}, DMA2_Channel1 (IRQ {}) NVIC priority {}".format(
            ok, ms, slot, DMA2_CHANNEL1_IRQN, priority
        )
    )
    good = ok and slot in (0, 1) and ms < BEGIN_LIMIT_MS and priority == IRQ_PRIORITY
    result(good, "{} ms, emplacement {}".format(ms, slot), "priorité {}".format(priority))
    check(ok, "begin() is False ({})".format(mic.error()))
    check(slot in (0, 1), "slot {}, neither 0 nor 1".format(slot))
    check(ms < BEGIN_LIMIT_MS, "begin() took {} ms, {} ms or more".format(ms, BEGIN_LIMIT_MS))
    check(priority == IRQ_PRIORITY, "NVIC priority {}, {} expected".format(priority, IRQ_PRIORITY))


def step_silence():
    mic, drv = started()
    prompt("Silence for 5 s: do not speak and do not touch the board.", "Silence", "pendant 5 s")
    r = run_levels(mic, drv, SILENCE_MS)
    r.describe("Silence")
    print(
        "  silence: mean {} dB SPL, min {}, max {} (bounds {} to {} dB SPL)".format(
            fmt(r.mean_db()),
            fmt(r.min_db) if r.numbers else "nan",
            fmt(r.max_db) if r.numbers else "nan",
            SILENCE_MIN_DB,
            SILENCE_MAX_DB,
        )
    )
    if r.windows:
        SILENCE_PEAK_DB[0] = r.mean_peak_db()
    inside = r.numbers > 0 and r.min_db >= SILENCE_MIN_DB and r.max_db <= SILENCE_MAX_DB
    good = r.windows > 0 and r.nans == 0 and r.overruns == 0 and r.dropped == 0 and inside
    result(
        good,
        "{} à {} dB SPL".format(fmt(r.min_db), fmt(r.max_db)) if r.numbers else "aucun niveau",
        "moyenne {}, {} NAN".format(fmt(r.mean_db()), r.nans),
    )
    check(r.windows > 0, "no window in 5 s")
    check(r.nans == 0, "read() gave NAN {} times".format(r.nans))
    check(r.overruns == 0, "{} samples lost (overruns())".format(r.overruns))
    check(r.dropped == 0, "{} DMA turns missed (dropped())".format(r.dropped))
    check(
        r.numbers > 0 and r.min_db >= SILENCE_MIN_DB,
        "read() below {} dB SPL in silence".format(SILENCE_MIN_DB),
    )
    check(
        r.numbers > 0 and r.max_db <= SILENCE_MAX_DB,
        "read() above {} dB SPL in silence".format(SILENCE_MAX_DB),
    )


def step_loud():
    mic, drv = started()
    if SILENCE_PEAK_DB[0] is None:
        prompt("Silence for 2 s first.", "Silence", "pendant 2 s")
        quiet = run_levels(mic, drv, SILENCE_REF_MS)
        quiet.describe("Silence")
        if quiet.windows:
            SILENCE_PEAK_DB[0] = quiet.mean_peak_db()
    silence = SILENCE_PEAK_DB[0]
    if silence is None:
        raise StepFailed("no window in the silence")
    prompt(
        "For 5 s, speak loudly or clap your hands close to the board.",
        "Parlez fort",
        "ou tapez dans les mains",
    )
    r = run_levels(mic, drv, LOUD_MS)
    r.describe("Loud")
    # The windows completed meanwhile: one more or one less at the edges.
    completed = r.elapsed_ms // mic.window()
    print(
        "  loudest peak {} dBFS, silence peaks {} dBFS; {} windows seen, about {} "
        "completed".format(fmt(r.max_peak_db), fmt(silence), r.windows, completed)
    )
    loud = r.max_peak_db > silence + LOUD_MARGIN_DB
    every = r.windows > 0 and r.windows + 1 >= completed
    result(
        loud and every,
        "pic +{} dB".format(fmt(r.max_peak_db - silence)),
        "{} fenêtres vues".format(r.windows),
    )
    check(loud, "loudest peak not {} dB above the silence".format(LOUD_MARGIN_DB))
    check(every, "level_ready() missed windows ({} of about {})".format(r.windows, completed))


def step_buzzer():
    mic, _ = started()
    show("Écoutez", "Le buzzer joue", "2, 3 puis 4 kHz")
    heard = []
    try:
        for f in TONES:
            tone(f)
            sleep_ms(100)  # let the sound and the filters settle
            values = [mic.frequency() for _ in range(3)]
            no_tone()
            sleep_ms(50)
            hz = median(values)
            heard.append(hz)
            print(
                "  played {} Hz, heard {} Hz (readings {})".format(
                    f, fmt(hz), ", ".join(fmt(v) for v in values)
                )
            )
    finally:
        no_tone()
    near = [
        not math.isnan(hz) and abs(hz - f) <= TONE_TOLERANCE * f for f, hz in zip(TONES, heard)
    ]
    result(
        all(near),
        "{} / {} Hz".format(fmt(heard[0]), fmt(heard[1])),
        "{} Hz".format(fmt(heard[2])),
    )
    for f, hz, ok in zip(TONES, heard, near):
        check(ok, "heard {} Hz for {} Hz, more than 1 % off".format(fmt(hz), f))


def step_load():
    _, drv = started()
    if not hasattr(drv, "conversion_stats"):
        print(
            "  NOTICE: this firmware has no conversion_stats() (built without IM34DT05_DIAG): "
            "flash a diagnostic firmware (make micropython-firmware IM34DT05_DIAG=1) to measure "
            "the load."
        )
        show("Passée", "Firmware sans", "IM34DT05_DIAG")
        sleep_ms(RESULT_MS)
        raise StepSkipped("firmware without IM34DT05_DIAG")
    show("Attendez", "Charge du processeur")
    drv.reset_conversion_stats()
    sleep_ms(LOAD_MS)
    blocks, average, longest = drv.conversion_stats()
    per_ms = cpu_hz() // 1000
    load = average * 100 / per_ms
    longest_load = longest * 100 / per_ms
    print(
        "  conversion at {} MHz: {} cycles per 1 ms block on average ({:.1f} %), longest {} "
        "({:.1f} %), {} blocks; at most {} %".format(
            per_ms // 1000, average, load, longest, longest_load, blocks, MAX_LOAD_PERCENT
        )
    )
    good = blocks > 0 and load <= MAX_LOAD_PERCENT
    result(good, "charge {:.1f} %".format(load), "au plus {} %".format(MAX_LOAD_PERCENT))
    check(blocks > 0, "no block measured")
    check(load <= MAX_LOAD_PERCENT, "conversion above {} % of the CPU".format(MAX_LOAD_PERCENT))


def write_file(r):
    """Write FILE_BYTES to WRITE_PATH and close it, reading every sample meanwhile."""
    chunk = bytearray(CHUNK_BYTES)
    for i in range(CHUNK_BYTES):
        chunk[i] = i & 0xFF
    f = open(WRITE_PATH, "wb")  # noqa: SIM115 (closed below, timed)
    try:
        written = 0
        while written < FILE_BYTES:
            written += f.write(chunk)
            r.poll()
    finally:
        t0 = ticks_ms()
        f.close()
        if hasattr(os, "sync"):
            os.sync()
        close_ms = ticks_diff(ticks_ms(), t0)
        r.poll()
    return written, close_ms


def guard_window(drv, r):
    """The peak of the guard window, reading the samples until it completes; None if it does not.

    The window started at set_window(), before r: it holds the whole write.
    """
    while not drv.level_ready():
        if ticks_diff(ticks_ms(), r.start) >= GUARD_WINDOW_MS + GUARD_MARGIN_MS:
            return None
        if not r.poll():
            sleep_ms(1)
    return drv.level()[1]


def step_file_write():
    mic, drv = started()
    prompt(
        "Silence for about 6 s: a 32 KB file is written to the flash meanwhile.",
        "Silence",
        "écriture d'un fichier",
    )
    try:
        ref = run_slices(drv, WRITE_REF_MS)
        ref.describe("Silence")
        if not ref.slices:
            raise StepFailed("no sample in the silence")
        mean_limit = ref.mean_peak_db() + WRITE_MARGIN_DB
        max_limit = ref.max_peak_db + WRITE_MAX_MARGIN_DB
        limit = max(mean_limit, max_limit)  # above both
        # The guard window starts now and holds the whole write; level()
        # takes the flag of the window before it.
        mic.set_window(GUARD_WINDOW_MS)
        drv.level()
        r = Slices(drv, limit)
        written, close_ms = write_file(r)
        write_ms = ticks_diff(ticks_ms(), r.start)
        guard = guard_window(drv, r)
        r.finish()
    finally:
        mic.set_window(LEVEL_WINDOW_MS)
        try:
            os.remove(WRITE_PATH)
        except OSError:
            pass
    r.describe("Writing, then silence")
    delivered = r.elapsed_ms * SAMPLES_PER_MS
    print(
        "  samples: {} examined, {} not examined (overruns()), about {} delivered".format(
            r.samples, r.overruns, delivered
        )
    )
    guard_db = None if guard is None else peak_db(guard)
    print(
        "  click thresholds: silence peak mean + {} dB = {} dBFS, silence peak max + {} dB = "
        "{} dBFS; a click is above both, {} dBFS".format(
            WRITE_MARGIN_DB,
            fmt(mean_limit),
            WRITE_MAX_MARGIN_DB,
            fmt(max_limit),
            fmt(limit),
        )
    )
    print(
        "  {} bytes written to {} in {} ms, close and sync {} ms; {} slices above {} dBFS; "
        "guard window of {} ms: peak {} dBFS".format(
            written,
            WRITE_PATH,
            write_ms,
            close_ms,
            r.above,
            fmt(limit),
            GUARD_WINDOW_MS,
            "none" if guard_db is None else fmt(guard_db),
        )
    )
    held = write_ms < GUARD_WINDOW_MS
    quiet = guard_db is not None and guard_db <= limit
    good = r.slices > 0 and r.dropped == 0 and r.above == 0 and held and quiet
    result(
        good,
        "{} pics, {} tours manqués".format(r.above, r.dropped),
        "garde {} dBFS".format("--" if guard_db is None else fmt(guard_db)),
    )
    check(r.slices > 0, "no sample while writing")
    check(r.dropped == 0, "{} DMA turns missed (dropped())".format(r.dropped))
    check(
        r.above == 0,
        "{} 10 ms slices of samples above both click thresholds ({} dBFS)".format(
            r.above, fmt(limit)
        ),
    )
    check(guard_db is not None, "the guard window did not complete")
    check(
        guard_db is None or guard_db <= limit,
        "guard window peak above both click thresholds ({} dBFS): a 10 ms window of the "
        "write held a click".format(fmt(limit)),
    )
    check(
        held,
        "the write lasted {} ms, longer than the guard window ({} ms)".format(
            write_ms, GUARD_WINDOW_MS
        ),
    )
    check_overruns(r)


def draw_coexist(db, presses, left_s):
    screen.clear()
    screen.title(head())
    screen.value(db if math.isnan(db) else round(db), "dB SPL", color=WHITE)  # NAN shows "--"
    screen.subtitle("A : {} appuis".format(presses), "reste {} s".format(left_s), color=LIGHT)
    screen.show()


def step_ble_screen_buttons():
    mic, drv = started()
    buttons = Buttons()
    if not buttons.begin():
        raise StepFailed("Buttons.begin() failed")
    ble = ble_start()
    try:
        prompt(
            "For 10 s, press A {} times, about once per second; the board advertises over BLE "
            "and redraws the screen at every turn of the loop.".format(TAPS),
            "A : {} appuis".format(TAPS),
            "un par seconde",
        )
        buttons.get_presses("A")  # what was pressed during the countdown does not count
        ref_start("A_BUTTON")
        r = Levels(mic, drv)
        presses = 0
        while ticks_diff(ticks_ms(), r.start) < COEXIST_MS:
            turn = ticks_ms()
            r.poll()
            presses += buttons.get_presses("A")
            r.poll()
            left = max(0, (COEXIST_MS - ticks_diff(ticks_ms(), r.start) + 999) // 1000)
            draw_coexist(r.last_db, presses, left)
            while ticks_diff(ticks_ms(), turn) < COEXIST_TURN_MS:
                if not r.poll():
                    sleep_ms(1)
        presses += buttons.get_presses("A")
        r.finish()
        finger = ref_stop()
    finally:
        ble_stop(ble)
    r.describe("BLE, screen and buttons")
    print(
        "  BLE advertising {}; A: {} presses (get_presses), {} taps seen by the 1 kHz "
        "reference".format(ble is not None, presses, finger)
    )
    # get_presses() must count what the reference saw; without it, the taps asked.
    if finger is None:
        counted = presses == TAPS
        missed = "{} presses on A counted, {} expected".format(presses, TAPS)
    else:
        counted = finger > 0 and presses == finger
        if finger != TAPS:
            print("  note: {} taps on A instead of {}".format(finger, TAPS))
        if finger == 0:
            missed = (
                "no tap on A seen by the 1 kHz reference, {} asked; {} presses counted".format(
                    TAPS, presses
                )
            )
        else:
            missed = (
                "{} presses on A counted, {} expected (the taps seen by the 1 kHz reference; {} "
                "asked)".format(presses, finger, TAPS)
            )
    good = ble is not None and r.windows > 0 and r.nans == 0 and r.dropped == 0 and counted
    result(
        good,
        "A : {} / {}".format(presses, finger if finger else TAPS),
        "{} NAN, {} tours manqués".format(r.nans, r.dropped),
    )
    check(ble is not None, "BLE advertising did not start")
    check(r.windows > 0, "no window in 10 s")
    check(r.nans == 0, "read() gave NAN {} times".format(r.nans))
    check(r.dropped == 0, "{} DMA turns missed (dropped())".format(r.dropped))
    check_overruns(r)
    check(counted, missed)


def step_clock_and_power_off():
    mic, drv = started()
    show("Attendez", "Horloge 32 MHz", "puis arrêt du micro")
    before = mic.read()
    machine.freq(SLOW_HZ)
    sleep_ms(100)
    machine.freq(CPU_HZ)
    sleep_ms(100)
    alive = drv.is_alive()  # False: the next read() relaunches the stream
    again = mic.read()
    print(
        "  read() {} dB SPL before machine.freq(); stream alive after it: {}; read() {} "
        "after the relaunch, at {} MHz".format(fmt(before), alive, fmt(again), cpu_hz() // 1000000)
    )
    Steami.imp34dt05().power_off()
    sleep_ms(100)
    first = mic.read()
    off_after_first = not drv.is_running()
    sleep_ms(200)
    second = mic.read()
    off = off_after_first and not drv.is_running()
    print(
        "  after power_off(): read() {} then {}; restarted {}".format(
            fmt(first), fmt(second), not off
        )
    )
    relaunched = not math.isnan(before) and not math.isnan(again)
    good = relaunched and math.isnan(first) and math.isnan(second) and off
    result(
        good,
        "relance : {}".format("oui" if relaunched else "non"),
        "puis {}".format("reste arrêté" if off else "relancé"),
    )
    check(not math.isnan(before), "read() gave NAN before machine.freq()")
    check(not math.isnan(again), "read() gave NAN after machine.freq()")
    check(math.isnan(first) and math.isnan(second), "read() gave a number after power_off()")
    check(off, "read() restarted the driver after power_off()")


def step_heap():
    mic, _ = started()
    show("Attendez", "Mesure du tas")
    mic.end()
    gc.collect()
    before = gc.mem_free()
    ok = mic.begin()
    gc.collect()
    after = gc.mem_free()
    taken = before - after
    print(
        "  gc.mem_free(): {} before begin(), {} after: {} bytes taken while running (about {} "
        "expected)".format(before, after, taken, HEAP_EXPECTED)
    )
    result(ok, "{} octets pris".format(taken), "environ {} attendus".format(HEAP_EXPECTED))
    check(ok, "begin() is False after end() ({})".format(mic.error()))


def restore_zone(raw):
    from daplink_bridge.device import DaplinkBridge

    try:
        bridge = DaplinkBridge(Steami.i2c())
        bridge.clear_config()
        if raw:
            bridge.write_config(raw)
        print("  config zone written back as it was ({} bytes)".format(len(raw)))
    except Exception as e:
        check(False, "the config zone could not be written back ({!r}): check it".format(e))


def run_offset(drv, ms, what):
    """The offset the driver adds to the level, and the mean level, over the windows of ms.

    The offset of a window is its dB SPL less the dB SPL of its dBFS at the
    volume, both from one level() call: the sound of the room cancels out.
    Returns (mean offset, mean dB SPL), NAN when no window came.
    """
    windows = nans = 0
    sum_offset = sum_db = 0.0
    low, high = float("inf"), float("-inf")
    drv.clear()
    start = ticks_ms()
    while ticks_diff(ticks_ms(), start) < ms:
        drv.clear()
        if not drv.level_ready():
            sleep_ms(1)
            continue
        _, _, dbfs, db_spl = drv.level()
        offset = db_spl - db_spl_from_dbfs(dbfs, drv.volume(), 0)
        if math.isnan(offset):
            nans += 1
            continue
        windows += 1
        sum_offset += offset
        sum_db += db_spl
        low = min(low, offset)
        high = max(high, offset)
    mean = sum_offset / windows if windows else NAN
    level = sum_db / windows if windows else NAN
    print(
        "  {}: offset min {} max {} mean {} dB over {} windows ({} NAN), level mean {} dB "
        "SPL".format(
            what,
            fmt(low) if windows else "nan",
            fmt(high) if windows else "nan",
            fmt(mean),
            windows,
            nans,
            fmt(level),
        )
    )
    return mean, level


def step_stored_offset():
    from daplink_bridge.device import DaplinkBridge
    from steami_config.device import SteamiConfig

    bridge = DaplinkBridge(Steami.i2c())
    # Older DAPLink firmwares lock up on config commands: none before this check.
    if not bridge.has_config_zone():
        raise StepFailed("DAPLink firmware without config zone: update it to run this step")
    raw = bridge.read_config()
    config = SteamiConfig(bridge)
    config.load_strict()  # ValueError on a zone that is not JSON: nothing is written
    prompt(
        "Silence for about 10 s: two measures of 3 s, the config zone is written in between.",
        "Silence",
        "pendant 10 s",
    )
    # Without offset: the one the board stored, if any, is taken off the driver.
    # The offset is measured in each window (see run_offset), not as the
    # difference of two silences: the room moved those by 1.4 dB on the V1c
    # (H3). The two silence means are printed for the record only.
    _, drv = started()
    drv.set_level_offset(0.0)
    baseline, quiet_db = run_offset(drv, OFFSET_MEASURE_MS, "Without offset")
    config.set_microphone_calibration(STORED_OFFSET_DB)
    try:
        config.save()
        Steami.end()  # a new board session reads the zone again
        _, drv = started()
        calibrated = Steami.calibrated(Chip.IMP34DT05)
        shifted, moved_db = run_offset(drv, OFFSET_MEASURE_MS, "With mi.o = 3.0")
    finally:
        restore_zone(raw)
        Steami.end()  # the next steps read the zone as it was
    shift = shifted - baseline
    print(
        "  silence read() mean {} dB SPL without offset, {} with mi.o = {} (the room moves "
        "them too)".format(fmt(quiet_db), fmt(moved_db), STORED_OFFSET_DB)
    )
    print(
        "  level offset {} dB without offset, {} with mi.o = {}: shift {} dB (calibrated "
        "{})".format(fmt(baseline), fmt(shifted), STORED_OFFSET_DB, fmt(shift), calibrated)
    )
    near = not math.isnan(shift) and abs(shift - STORED_OFFSET_DB) <= OFFSET_TOLERANCE_DB
    result(calibrated and near, "décalage {} dB".format(fmt(shift)), "attendu : 3.0 dB")
    check(calibrated, "the stored offset was not applied (Steami.calibrated())")
    check(
        near,
        "level offset moved by {} dB, {} +/- {} expected".format(
            fmt(shift), STORED_OFFSET_DB, OFFSET_TOLERANCE_DB
        ),
    )


def step_soft_reset_part_a():
    started()
    show("Attendez", "Soft reset, partie A")
    en = machine.mem32[DMA2_CCR1] & 1
    irq = machine.mem32[NVIC_ISER1] & (1 << (DMA2_CHANNEL1_IRQN - 32))
    print(
        "  DMA2_Channel1 CCR EN {}, IRQ {} enabled in NVIC ISER1: {}".format(
            en, DMA2_CHANNEL1_IRQN, irq != 0
        )
    )
    result(
        en == 1 and irq != 0, "canal DMA actif : {}".format("oui" if en else "non"), "puis STEP=12"
    )
    check(en == 1, "DMA2_Channel1 CCR EN is 0 while the microphone runs")
    check(irq != 0, "IRQ {} not enabled in NVIC ISER1".format(DMA2_CHANNEL1_IRQN))
    SOFT_RESET_PENDING[0] = True  # the microphone keeps running until the soft reset


def step_soft_reset_part_b():
    show("Attendez", "Soft reset, partie B")
    en = CCR1_AT_START & 1
    print(
        "  DMA2_Channel1 CCR at the start of the program: 0x{:08x}, EN {}".format(
            CCR1_AT_START & 0xFFFFFFFF, en
        )
    )
    check(en == 0, "the soft reset left DMA2_Channel1 enabled (the finaliser did not stop it)")
    gc.collect()
    m0 = gc.mem_free()
    mic = Microphone()
    ok = mic.begin()
    check(ok, "begin() is False after the soft reset ({})".format(mic.error()))
    guard = bytearray(GUARD_BYTES)
    for i in range(GUARD_BYTES):
        guard[i] = i & 0xFF
    sleep_ms(CAPTURE_MS)
    changed = sum(1 for i in range(GUARD_BYTES) if guard[i] != i & 0xFF)
    del guard
    mic.end()
    gc.collect()
    m1 = gc.mem_free()
    print(
        "  {} of {} guard bytes changed during {} ms of capture; gc.mem_free() {} before "
        "begin(), {} after end()".format(changed, GUARD_BYTES, CAPTURE_MS, m0, m1)
    )
    good = en == 0 and ok and changed == 0 and abs(m0 - m1) <= HEAP_TOLERANCE
    result(
        good,
        "canal arrêté : {}".format("oui" if en == 0 else "non"),
        "tas rendu : {} o".format(m0 - m1),
    )
    check(changed == 0, "{} bytes of the heap changed beside the DMA buffers".format(changed))
    check(
        abs(m0 - m1) <= HEAP_TOLERANCE,
        "the heap is {} bytes off after end(), more than {}".format(m0 - m1, HEAP_TOLERANCE),
    )


STEPS_RUN = (
    (1, "begin, slot, duration, NVIC priority", step_begin),
    (2, "silence", step_silence),
    (3, "loud voice or claps", step_loud),
    (4, "buzzer frequencies", step_buzzer),
    (5, "conversion load", step_load),
    (6, "silence while writing a file", step_file_write),
    (7, "BLE, screen and buttons together", step_ble_screen_buttons),
    (8, "machine.freq() relaunch, power_off()", step_clock_and_power_off),
    (9, "heap taken while running", step_heap),
    (10, "stored offset (D4)", step_stored_offset),
    (11, "soft reset, part A", step_soft_reset_part_a),
    (12, "soft reset, part B (STEP=12)", step_soft_reset_part_b),
)

for number, name, run in STEPS_RUN:
    if STEP and number != STEP:
        continue
    if not STEP and number == SOFT_RESET_STEP:
        continue
    step = number
    failures = []
    status = "PASS"
    print("\n=== Step {}/{}: {} ===".format(number, STEPS, name))
    try:
        run()
    except StepSkipped as e:
        status = "SKIP"
        failures.append(str(e))
    except StepFailed as e:
        check(False, str(e))
    except Exception as e:
        sys.print_exception(e)
        failures.append("exception: {!r}".format(e))
    if status != "SKIP" and failures:
        status = "FAIL"
    print(
        "Step {}: {}".format(
            number, status + ("" if status == "PASS" else ": " + "; ".join(failures))
        )
    )
    results.append((number, name, status, failures))

print("\n=== Summary ===")
for number, name, status, fails in results:
    print(
        "{:>2} {:<40} {}".format(
            number, name, status + ("" if status == "PASS" else ": " + "; ".join(fails))
        )
    )
passed = sum(1 for r in results if r[2] == "PASS")
failed = sum(1 for r in results if r[2] == "FAIL")
skipped = len(results) - passed - failed
print("{} passed, {} failed, {} skipped".format(passed, failed, skipped))
show(
    "Fin",
    "{} réussies, {} en écart".format(passed, failed),
    "puis STEP=12" if SOFT_RESET_PENDING[0] else None,
    GREEN if failed == 0 else RED,
)
if SOFT_RESET_PENDING[0]:
    print("Relancer avec STEP=12 pour finir le test du soft reset")
