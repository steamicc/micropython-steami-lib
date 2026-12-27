"""Mock tests of the interrupts turned off around a background Jacdac frame (issue #916)."""

import ast
import builtins
import importlib

import pytest

from tests.fake_machine.jacdac_line import LIB, FakeClock, FakeLine, cleanup_jacdac, load_jacdac

ISER, ICER = 0xE000E100, 0xE000E180
REPL = 37  # LPUART1 on the STM32WB55
ON = {12, 28, 31, 36, 37, 44, 63}  # a DMA channel, TIM2, the two UARTs, the radio...


class FakeNvic:
    """The NVIC from ISER0 as bytes: a 1 stored in ISER turns an interrupt on, a 1 stored
    in ICER (0x80 bytes further) turns it off; both read as the interrupts that are on."""

    def __init__(self, on):
        self.on = set(on)

    def __len__(self):
        return 0x88

    def __getitem__(self, i):
        if i < 8 or i >= 0x80:
            first = (i & 7) * 8
            return sum(1 << bit for bit in range(8) if first + bit in self.on)
        return 0

    def __setitem__(self, i, value):
        assert i < 8 or i >= 0x80, "a store outside ISER0-1 and ICER0-1"
        for bit in range(8):
            if value >> bit & 1:
                number = (i & 7) * 8 + bit
                if i < 8:
                    self.on.add(number)
                else:
                    self.on.discard(number)


@pytest.fixture
def native(monkeypatch):
    """The native functions, run on a FakeNvic in place of the registers."""
    load_jacdac()
    module = importlib.import_module("jacdac_native")
    word_view = builtins.ptr32

    def use(nvic):
        monkeypatch.setattr(builtins, "ptr32", lambda address: word_view({ISER: nvic}[address]))
        return module

    yield use
    cleanup_jacdac()


ALL = -1
BUT_REPL = ~(1 << (REPL - 32))  # in the second word of the NVIC


def test_irqs_turns_off_all_but_the_interrupt_kept_mock(native):
    nvic = FakeNvic(ON)
    native(nvic).irqs(bytearray(8), ALL, BUT_REPL)
    assert nvic.on == {REPL}


def test_irqs_gives_back_the_interrupts_that_were_on_mock(native):
    nvic = FakeNvic(ON)
    saved = bytearray(8)
    module = native(nvic)
    module.irqs(saved, ALL, BUT_REPL)
    module.irqs(saved, 0, 0)
    assert nvic.on == ON


def test_an_interrupt_that_was_off_stays_off_mock(native):
    nvic = FakeNvic({28})  # the one kept is off too: not turned on
    saved = bytearray(8)
    module = native(nvic)
    module.irqs(saved, ALL, BUT_REPL)
    assert nvic.on == set()
    module.irqs(saved, 0, 0)
    assert nvic.on == {28}


def test_an_interrupt_of_the_first_word_can_be_kept_mock(native):
    nvic = FakeNvic(ON)
    native(nvic).irqs(bytearray(8), ~(1 << 12), ALL)
    assert nvic.on == {12}


def test_irqs_gives_them_back_once_mock(native):
    """A second call that gives back, after a frame whose first call did not run, must not
    turn on what the program turned off since the frame before."""
    nvic = FakeNvic(ON)
    saved = bytearray(8)
    module = native(nvic)
    module.irqs(saved, ALL, BUT_REPL)
    module.irqs(saved, 0, 0)
    nvic.on = {REPL}
    module.irqs(saved, 0, 0)
    assert nvic.on == {REPL}


def test_a_call_first_gives_back_what_the_call_before_turned_off_mock(native):
    """One function for both: it never loses the interrupts of a call left without its
    second one."""
    nvic = FakeNvic(ON)
    saved = bytearray(8)
    module = native(nvic)
    module.irqs(saved, ALL, ALL)
    module.irqs(saved, ALL, BUT_REPL)
    assert nvic.on == {REPL}
    module.irqs(saved, 0, 0)
    assert nvic.on == ON


@pytest.fixture
def fallback():
    """The plain-Python versions of the port, on the fake mem32."""
    load_jacdac(native=False)
    port = importlib.import_module("jacdac_port_stm32wb")
    line = FakeLine(FakeClock())
    yield port, line
    cleanup_jacdac()


def test_fallback_leaves_the_interrupts_alone_mock(fallback):
    """Without the native code a frame holds long silences anyway (J03): the background
    frames keep their interrupts on, as before."""
    port, line = fallback
    line.log.clear()
    port.irqs(bytearray(8), ALL, BUT_REPL)
    port.irqs(bytearray(8), 0, 0)
    assert line.log == []


def _statement_lists(tree):
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            statements = getattr(node, name, None)
            if isinstance(statements, list):
                yield statements


def _calls(statement, name):
    value = getattr(statement, "value", None)
    return isinstance(value, ast.Call) and getattr(value.func, "id", None) == name


def test_nothing_can_skip_what_gives_the_interrupts_back_mock():
    """MicroPython raises a pending Ctrl-C, and runs the scheduled callbacks, at a jump of
    the bytecode: an `if` between disable_irq() and the try that gives the interrupts back,
    or in its finally, lets a KeyboardInterrupt leave the board with the interrupts off (a
    dead REPL with all of them, no buttons nor timers with those of a background frame).
    So: the try right after disable_irq(), and only plain calls in the finally."""
    tree = ast.parse((LIB / "jacdac_port_stm32wb.py").read_text())
    cuts = 0
    for statements in _statement_lists(tree):
        for cut, following in zip(statements, [*statements[1:], None]):
            if not (isinstance(cut, ast.Assign) and _calls(cut, "disable_irq")):
                continue
            cuts += 1
            assert isinstance(following, ast.Try) and following.finalbody
            for statement in following.finalbody:
                assert isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
            last = following.finalbody[-1]
            assert _calls(last, "enable_irq")
    assert cuts == 2  # a frame of the program, a frame of the background
