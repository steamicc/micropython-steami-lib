"""Mock tests of the mcp23009e interrupt path (issue #465).

A small register model of the MCP23009 (tests/fake_machine/mcp23009.py)
stands for the chip on the I2C bus.

The tests call interrupt_event() where the scheduled soft IRQ would run on
the board, so they can delay it after a press, as a long blocking call
does on a V1c.
"""

import ast
import importlib
import sys
from itertools import pairwise
from pathlib import Path

import pytest

from tests.fake_machine import FakePin
from tests.fake_machine.mcp23009 import (
    ADDR,
    DEFVAL,
    DOWN,
    DPAD,
    GPINTEN,
    GPIO,
    INTCAP,
    INTCON,
    INTF,
    LEFT,
    RELEASED,
    RIGHT,
    UP,
    FakeMCP23009,
)
from tests.runner.executor import cleanup_driver, load_driver_mock


@pytest.fixture
def drv(monkeypatch):
    module, _ = load_driver_mock("mcp23009e", None)
    monkeypatch.setattr(module, "sleep_ms", lambda ms: None)
    module.pin = importlib.import_module("mcp23009e.pin")
    module.active_low_pin = importlib.import_module("mcp23009e.active_low_pin")
    yield module
    cleanup_driver("mcp23009e")


@pytest.fixture
def chip():
    return FakeMCP23009()


@pytest.fixture
def dev(drv, chip):
    return drv.MCP23009E(chip, ADDR, reset_pin=FakePin(0))


def dpad_pin(drv, dev, gp):
    pin_cls = drv.pin.MCP23009Pin
    return pin_cls(dev, gp, pin_cls.IN, pin_cls.PULL_UP)


def recorder(events, name):
    """Handler that logs the captured and the current level of its pin."""

    def handler(pin):
        events.append((name, pin.irq_level(), pin.value()))

    return handler


BOTH = 1 | 2  # IRQ_FALLING | IRQ_RISING


# ----- Captured level -----


def test_irq_level_is_none_before_any_interrupt(drv, dev):
    btn = dpad_pin(drv, dev, UP)
    assert btn.irq_level() is None


def test_handler_sees_press_released_before_it_runs(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    chip.release(UP)  # released before the soft IRQ runs
    dev.interrupt_event()
    # The press, with the captured level, then the release read from GPIO.
    assert events == [("UP", 0, 1), ("UP", 1, 1)]


def test_press_then_release_each_reported(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("UP", 0, 0), ("UP", 1, 1)]


def test_value_in_handler_reads_current_gpio(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, LEFT)
    btn.irq(recorder(events, "LEFT"), BOTH)
    chip.press(LEFT)
    dev.interrupt_event()
    assert events == [("LEFT", 0, 0)]
    # value() reads GPIO again once the handler has run.
    chip.release(LEFT)
    assert btn.value() == 1
    assert btn.irq_level() == 0


def test_change_callback_gets_level_from_intcap(drv, dev, chip):
    levels = []
    dpad_pin(drv, dev, RIGHT)
    dev.interrupt_on_change(RIGHT, levels.append)
    chip.press(RIGHT)
    chip.release(RIGHT)
    dev.interrupt_event()
    assert levels == [0, 1]


def test_intcc_set_clears_on_intcap_read(drv, dev, chip):
    dev.set_iocon(0x01)  # INTCC: reading INTCAP clears the interrupt
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    chip.release(UP)
    chip.log.clear()
    dev.interrupt_event()
    assert chip.log[:3] == [("r", INTF), ("r", INTCAP), ("r", GPIO)]
    assert events == [("UP", 0, 1), ("UP", 1, 1)]
    # Datasheet 1.7.4, note: the release made while INTF was set is still
    # there when the read clears it, so the interrupt sets again.
    assert chip.regs[INTF] == 1 << UP
    dev.interrupt_event()
    assert chip.regs[INTF] == 0
    assert events == [("UP", 0, 1), ("UP", 1, 1)]


def test_interrupt_set_again_after_a_tap_gives_no_second_event(drv, dev, chip):
    # The release made while INTF was set is still pending once the read
    # clears the interrupt, which sets again with a new INTCAP. The next read
    # finds the level it already reported: no second event.
    levels = []
    dpad_pin(drv, dev, UP)
    dev.interrupt_on_change(UP, levels.append)
    chip.press(UP)
    chip.release(UP)
    dev.interrupt_event()
    assert chip.regs[INTF] == 1 << UP
    assert chip.regs[INTCAP] == RELEASED
    dev.interrupt_event()
    assert chip.regs[INTF] == 0
    assert levels == [0, 1]


def test_active_low_pin_inverts_captured_level(drv, dev, chip):
    pin_cls = drv.active_low_pin.MCP23009ActiveLowPin
    btn = pin_cls(dev, UP, pin_cls.IN, pin_cls.PULL_UP)
    assert btn.irq_level() is None
    events = []
    btn.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    chip.release(UP)
    dev.interrupt_event()
    # Logical level: pressed is 1 on an active-low pin.
    assert events == [("UP", 1, 0), ("UP", 0, 0)]


# ----- Edge filters -----


def test_falling_only_handler(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, DOWN)
    btn.irq(recorder(events, "DOWN"), btn.IRQ_FALLING)
    chip.press(DOWN)
    dev.interrupt_event()
    chip.release(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]


def test_falling_only_handler_with_late_soft_irq(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, DOWN)
    btn.irq(recorder(events, "DOWN"), btn.IRQ_FALLING)
    chip.press(DOWN)
    chip.release(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 1)]


def test_rising_only_handler(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, DOWN)
    btn.irq(recorder(events, "DOWN"), btn.IRQ_RISING)
    chip.press(DOWN)
    dev.interrupt_event()
    assert events == []
    chip.release(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 1, 1)]


def test_device_falling_and_rising_callbacks(drv, dev, chip):
    calls = []
    dpad_pin(drv, dev, LEFT)
    dpad_pin(drv, dev, RIGHT)
    dev.interrupt_on_falling(LEFT, lambda: calls.append("fall"))
    dev.interrupt_on_rising(RIGHT, lambda: calls.append("rise"))
    chip.press(LEFT)
    dev.interrupt_event()
    chip.press(RIGHT)
    dev.interrupt_event()
    chip.release(LEFT)
    dev.interrupt_event()
    chip.release(RIGHT)
    dev.interrupt_event()
    assert calls == ["fall", "rise"]


def test_interrupt_on_raising_is_a_deprecated_alias(drv, dev, chip):
    # Old spelling kept for the whole 1.x series (arduino-steami-lib#183).
    assert drv.MCP23009E.interrupt_on_raising is drv.MCP23009E.interrupt_on_rising
    calls = []
    dpad_pin(drv, dev, RIGHT)
    dev.interrupt_on_raising(RIGHT, lambda: calls.append("rise"))
    chip.press(RIGHT)
    dev.interrupt_event()
    chip.release(RIGHT)
    dev.interrupt_event()
    assert calls == ["rise"]


# ----- Registration -----


def test_registering_dpad_handlers_fires_no_event(drv, dev, chip):
    events = []
    pins = [dpad_pin(drv, dev, gp) for gp in DPAD]
    chip.reference = 0x00  # port value before the pull-ups were set
    for gp, pin in zip(DPAD, pins):
        pin.irq(recorder(events, gp), BOTH)
    dev.interrupt_event()  # the soft IRQ, if INT was raised
    assert events == []
    assert chip.regs[INTF] == 0


def _reregister_with_pending_press(drv, dev, chip):
    first = []
    second = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(first, "first"), BOTH)
    chip.press(UP)  # the soft IRQ has not run yet
    assert chip.regs[INTF] == 1 << UP
    btn.irq(recorder(second, "second"), BOTH)
    assert chip.regs[INTF] == 0
    dev.interrupt_event()
    assert first == []
    assert second == []


def test_reregistration_clears_pending_interrupt(drv, dev, chip):
    _reregister_with_pending_press(drv, dev, chip)


def test_reregistration_clears_pending_interrupt_with_intcc(drv, dev, chip):
    dev.set_iocon(0x01)
    _reregister_with_pending_press(drv, dev, chip)


def test_callback_stored_and_interrupt_cleared_before_gpinten(drv, dev, chip):
    """A soft IRQ that runs as GPINTEN is written finds the new callback
    and no stale interrupt."""
    events = []
    seen = []
    btn = dpad_pin(drv, dev, UP)
    chip.reference = 0x00  # a change latched before registration

    def on_write(reg, value):
        if reg == GPINTEN and value & (1 << UP):
            seen.append((dev.events_change[UP] is not None, chip.regs[INTF]))
            dev.interrupt_event()

    chip.on_write = on_write
    btn.irq(recorder(events, "UP"), BOTH)
    assert seen == [(True, 0)]
    assert events == []


def test_press_at_enable_time_reaches_new_handler(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)

    def on_write(reg, value):
        if reg == GPINTEN and value & (1 << UP):
            chip.press(UP)
            dev.interrupt_event()

    chip.on_write = on_write
    btn.irq(recorder(events, "UP"), BOTH)
    assert events == [("UP", 0, 0)]


def test_intcon_written_before_gpinten(drv, dev, chip):
    dpad_pin(drv, dev, UP)
    chip.log.clear()
    dev.interrupt_on_change(UP, lambda level: None)
    writes = [reg for op, reg in chip.log if op == "w"]
    assert writes.index(INTCON) < writes.index(GPINTEN)


def test_pending_event_on_other_pin_is_kept(drv, dev, chip):
    events = []
    down = dpad_pin(drv, dev, DOWN)
    up = dpad_pin(drv, dev, UP)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(DOWN)  # the soft IRQ has not run yet
    up.irq(recorder(events, "UP"), BOTH)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]


def test_handler_run_at_registration_can_enable_another_pin(drv, dev, chip):
    """A handler called during a registration enables DOWN: the
    registration must not write back an older GPINTEN without DOWN."""
    events = []
    left = dpad_pin(drv, dev, LEFT)
    down = dpad_pin(drv, dev, DOWN)
    right = dpad_pin(drv, dev, RIGHT)

    def on_left(pin):
        events.append(("LEFT", pin.irq_level()))
        down.irq(recorder(events, "DOWN"), BOTH)

    left.irq(on_left, BOTH)
    chip.press(LEFT)  # pending when RIGHT is registered
    right.irq(recorder(events, "RIGHT"), BOTH)
    assert events == [("LEFT", 0)]
    assert chip.regs[GPINTEN] == (1 << LEFT) | (1 << DOWN) | (1 << RIGHT)
    chip.press(DOWN)
    dev.interrupt_event()
    assert events == [("LEFT", 0), ("DOWN", 0, 0)]


def test_handler_run_at_registration_can_disable_its_pin(drv, dev, chip):
    """A one-shot handler, called during a registration, disables its own
    pin: the registration must not enable it again."""
    events = []
    left = dpad_pin(drv, dev, LEFT)
    right = dpad_pin(drv, dev, RIGHT)

    def once(pin):
        events.append("LEFT")
        dev.disable_interrupt(LEFT)

    left.irq(once, BOTH)
    chip.press(LEFT)
    right.irq(recorder(events, "RIGHT"), BOTH)
    assert events == ["LEFT"]
    assert chip.regs[GPINTEN] == 1 << RIGHT


def test_soft_irq_after_registration_read_reports_event_once(drv, dev, chip):
    """The soft IRQ of a DOWN press runs at the first scheduler point after
    the interrupt is read during the registration of UP (just after the
    GPINTEN write, which follows the read with no jump): one DOWN event."""
    events = []
    down = dpad_pin(drv, dev, DOWN)
    up = dpad_pin(drv, dev, UP)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(DOWN)
    ran = []

    def on_write(reg, value):
        if reg == GPINTEN and value & (1 << UP) and not ran:
            ran.append(reg)
            dev.interrupt_event()

    chip.on_write = on_write
    up.irq(recorder(events, "UP"), BOTH)
    assert ran == [GPINTEN]
    assert events == [("DOWN", 0, 0)]


# Statements and expressions that compile to a jump in MicroPython.
JUMPS = (ast.If, ast.IfExp, ast.BoolOp, ast.For, ast.While, ast.Try)


def _device_function(name):
    path = Path(__file__).parents[1] / "lib/mcp23009e/mcp23009e/device.py"
    tree = ast.parse(path.read_text())
    return next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == name
    )


def test_interrupt_read_and_queueing_have_no_scheduler_point():
    """MicroPython runs scheduled soft IRQs at jumps (if, loops, and, or).
    None may sit between the INTF read, the read that clears the interrupt,
    the update of the last known levels and the queueing of the events, or
    a soft IRQ could report the same event a second time, compare with
    stale levels, or queue its later events first."""
    func = _device_function("_read_interrupt")
    calls = [
        sub
        for sub in ast.walk(func)
        if isinstance(sub, ast.Call)
        and isinstance(sub.func, ast.Attribute)
        and sub.func.attr == "_read_reg"
    ]
    assert len(calls) == 3
    for sub in ast.walk(func):
        assert not isinstance(sub, JUMPS)


def test_registration_has_no_scheduler_point_before_dispatch():
    """From the INTCON write to the GPINTEN write, the registration has no
    jump: a soft IRQ runs only once gpx is enabled, its level is read and
    the pending events are queued. The jumps of the bus error handling
    (#520) come after the GPINTEN write, around the dispatch."""
    func = _device_function("_send_enable_interrupt")
    for sub in ast.walk(func):
        assert not isinstance(sub, JUMPS)
    last = func.body[-1]
    assert isinstance(last, ast.Expr)
    assert last.value.func.attr == "_write_reg"
    assert last.value.args[0].id == "_MCP23009_GPINTEN"
    calls = [
        sub.func.attr
        for sub in ast.walk(_device_function("_enable_interrupt"))
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
    ]
    assert calls.index("_send_enable_interrupt") < calls.index("_dispatch_queued")


@pytest.mark.parametrize("name", ("_send_enable_interrupt", "_send_disable_interrupt"))
def test_register_read_modify_writes_have_no_scheduler_point(name):
    """Each read-modify-write of GPINTEN, INTCON or DEFVAL is one statement
    with no jump: a soft IRQ run between the read and the write could change
    the register and have its change overwritten."""
    func = _device_function(name)
    writes = [
        node
        for node in ast.walk(func)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "_write_reg"
    ]
    assert len(writes) >= 1
    for call in writes:
        # The read is inside the write call itself.
        assert any(
            isinstance(sub, ast.Attribute) and sub.attr == "_read_reg" for sub in ast.walk(call)
        )
        for sub in ast.walk(call):
            assert not isinstance(sub, JUMPS)
            assert not (isinstance(sub, ast.Name) and sub.id == "_set_bit")


def test_disable_interrupt_stops_callbacks(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    dev.disable_interrupt(UP)
    chip.press(UP)
    dev.interrupt_event()
    assert events == []


# ----- Changes the chip misses while an interrupt is pending -----


def register_dpad(drv, dev, events):
    pins = {}
    for name, gp in (("UP", UP), ("DOWN", DOWN), ("LEFT", LEFT), ("RIGHT", RIGHT)):
        pins[name] = dpad_pin(drv, dev, gp)
        pins[name].irq(recorder(events, name), BOTH)
    return pins


def test_v1c_lost_release_during_pending_press(drv, dev, chip):
    """V1c measurement (a): LEFT pressed, then UP pressed; LEFT released
    while the UP interrupt is pending. The chip never signals the LEFT
    release: the driver reports it from GPIO, after the UP press."""
    events = []
    register_dpad(drv, dev, events)
    chip.press(LEFT)
    dev.interrupt_event()
    chip.press(UP)
    chip.release(LEFT)  # INTF is set (UP): no interrupt for LEFT
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    chip.press(LEFT)
    dev.interrupt_event()
    assert events == [
        ("LEFT", 0, 0),
        ("UP", 0, 0),
        ("LEFT", 1, 1),
        ("UP", 1, 1),
        ("LEFT", 0, 0),
    ]


def test_v1c_lost_press_during_pending_press(drv, dev, chip):
    """V1c measurement (b): RIGHT released, UP pressed, RIGHT pressed while
    the UP interrupt is pending, then RIGHT released. Without the GPIO
    comparison, the release came with no press before it."""
    events = []
    register_dpad(drv, dev, events)
    chip.press(RIGHT)
    dev.interrupt_event()
    chip.release(RIGHT)
    dev.interrupt_event()
    chip.press(UP)
    chip.press(RIGHT)  # INTF is set (UP): no interrupt for RIGHT
    dev.interrupt_event()
    chip.release(RIGHT)
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == [
        ("RIGHT", 0, 0),
        ("RIGHT", 1, 1),
        ("UP", 0, 0),
        ("RIGHT", 0, 0),
        ("RIGHT", 1, 1),
        ("UP", 1, 1),
    ]


def test_short_tap_gives_press_then_release(drv, dev, chip):
    levels = []
    btn = dpad_pin(drv, dev, DOWN)

    def handler(pin):
        levels.append(pin.irq_level())

    btn.irq(handler, BOTH)
    chip.press(DOWN)
    chip.release(DOWN)
    dev.interrupt_event()
    assert levels == [0, 1]
    dev.interrupt_event()
    assert levels == [0, 1]


def test_captured_level_equal_to_last_known_is_not_reported_twice(drv, dev, chip):
    """With IOCON.INTCC, reading INTCAP clears the interrupt: a press just
    after it raises a new interrupt and is also read in GPIO. The press is
    reported once, from GPIO; the next interrupt captures the same level."""
    dev.set_iocon(0x01)
    events = []
    register_dpad(drv, dev, events)
    chip.press(DOWN)

    def on_read(reg):
        if reg == INTCAP and chip.pins & (1 << UP):  # UP still released
            chip.press(UP)

    chip.on_read = on_read
    dev.interrupt_event()
    chip.on_read = None
    assert chip.regs[INTF] == 1 << UP
    assert events == [("DOWN", 0, 0), ("UP", 0, 0)]
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0), ("UP", 0, 0)]
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0), ("UP", 0, 0), ("UP", 1, 1)]


def test_falling_only_filters_changes_found_in_gpio(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)
    up.irq(recorder(events, "UP"), BOTH)
    down.irq(recorder(events, "DOWN"), down.IRQ_FALLING)
    chip.press(UP)
    chip.press(DOWN)  # missed by the chip, found in GPIO
    dev.interrupt_event()
    chip.release(UP)
    chip.release(DOWN)  # missed by the chip, found in GPIO
    dev.interrupt_event()
    assert events == [("UP", 0, 0), ("DOWN", 0, 0), ("UP", 1, 1)]


def test_rising_only_filters_changes_found_in_gpio(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)
    up.irq(recorder(events, "UP"), BOTH)
    down.irq(recorder(events, "DOWN"), down.IRQ_RISING)
    chip.press(UP)
    chip.press(DOWN)  # missed by the chip, found in GPIO
    dev.interrupt_event()
    chip.release(UP)
    chip.release(DOWN)  # missed by the chip, found in GPIO
    dev.interrupt_event()
    assert events == [("UP", 0, 0), ("UP", 1, 1), ("DOWN", 1, 1)]


def test_device_callbacks_get_changes_found_in_gpio(drv, dev, chip):
    calls = []
    dpad_pin(drv, dev, UP)
    dpad_pin(drv, dev, LEFT)
    dev.interrupt_on_change(UP, lambda level: calls.append(("UP", level)))
    dev.interrupt_on_falling(LEFT, lambda: calls.append("fall"))
    dev.interrupt_on_rising(LEFT, lambda: calls.append("rise"))
    chip.press(UP)
    chip.press(LEFT)
    chip.release(LEFT)
    chip.press(LEFT)  # pressed at the service, after a missed tap
    dev.interrupt_event()
    assert calls == [("UP", 0), "fall"]


def test_registration_takes_held_level_without_event(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, LEFT)
    chip.press(LEFT)  # held before the registration
    btn.irq(recorder(events, "LEFT"), BOTH)
    other = dpad_pin(drv, dev, UP)
    other.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    dev.interrupt_event()
    assert events == [("UP", 0, 0)]
    chip.release(LEFT)
    dev.interrupt_event()
    assert events == [("UP", 0, 0), ("LEFT", 1, 1)]


def test_registration_takes_released_level_without_event(drv, dev, chip):
    events = []
    register_dpad(drv, dev, events)
    chip.press(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]


def test_registration_during_pending_interrupt_takes_level(drv, dev, chip):
    """UP is registered while a DOWN press is pending and UP is held: the
    DOWN press is reported, UP gets its level and no event."""
    events = []
    down = dpad_pin(drv, dev, DOWN)
    up = dpad_pin(drv, dev, UP)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(DOWN)
    chip.press(UP)
    up.irq(recorder(events, "UP"), BOTH)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0), ("UP", 1, 1)]


def test_disable_interrupt_stops_changes_found_in_gpio(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)
    up.irq(recorder(events, "UP"), BOTH)
    down.irq(recorder(events, "DOWN"), BOTH)
    dev.disable_interrupt(UP)
    # A callback put back by hand does not make UP enabled again.
    dev.events_change[UP] = lambda level: events.append(("UP", level))
    chip.press(DOWN)
    chip.press(UP)
    dev.interrupt_event()
    chip.release(UP)
    chip.release(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0), ("DOWN", 1, 1)]


def test_disable_with_pending_interrupt_reports_nothing(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)  # pending
    dev.disable_interrupt(UP)
    dev.interrupt_event()
    assert events == []


def test_pin_not_interrupt_enabled_is_never_reported(drv, dev, chip):
    events = []
    down = dpad_pin(drv, dev, DOWN)
    dpad_pin(drv, dev, LEFT)
    down.irq(recorder(events, "DOWN"), BOTH)
    # A callback stored without enabling the interrupt of LEFT.
    dev.events_change[LEFT] = lambda level: events.append(("LEFT", level))
    chip.press(DOWN)
    chip.press(LEFT)
    dev.interrupt_event()
    chip.release(LEFT)
    chip.release(DOWN)
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0), ("DOWN", 1, 1)]


def test_reenabled_pin_takes_its_level_again(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    dev.disable_interrupt(UP)
    chip.press(UP)  # not reported: disabled
    btn.irq(recorder(events, "UP"), BOTH)
    dev.interrupt_event()
    assert events == []
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("UP", 1, 1)]


def test_soft_irq_during_dispatch_reports_each_change_once(drv, dev, chip):
    """A soft IRQ that runs while the handlers of an earlier service are
    called (registration from main code) compares with the levels already
    updated: no event twice, none lost."""
    events = []
    down = dpad_pin(drv, dev, DOWN)
    up = dpad_pin(drv, dev, UP)
    left = dpad_pin(drv, dev, LEFT)
    nested = []

    def on_down(pin):
        events.append(("DOWN", pin.irq_level()))
        if not nested:
            nested.append(1)
            chip.release(DOWN)
            dev.interrupt_event()  # soft IRQ at a jump of the dispatch

    down.irq(on_down, BOTH)
    up.irq(recorder(events, "UP"), BOTH)
    chip.press(DOWN)
    chip.press(UP)  # missed by the chip, found in GPIO
    left.irq(recorder(events, "LEFT"), BOTH)  # services the DOWN press
    dev.interrupt_event()
    # The DOWN release comes from the nested service: it is reported after
    # the UP press still queued by the outer one.
    assert events == [("DOWN", 0), ("UP", 0, 0), ("DOWN", 1)]


# ----- Services nested in a dispatch -----


def test_nested_registration_keeps_order_of_queued_changes(drv, dev, chip):
    """LEFT is pressed, UP is pressed while LEFT is pending (missed by the
    chip, found in GPIO) and released just after the GPIO read. The LEFT
    handler registers DOWN: the UP release, read by that registration, comes
    after the UP press."""
    events = []
    left = dpad_pin(drv, dev, LEFT)
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)

    def on_left(pin):
        events.append(("LEFT", pin.irq_level()))
        down.irq(recorder(events, "DOWN"), BOTH)

    left.irq(on_left, BOTH)
    up.irq(recorder(events, "UP"), BOTH)
    chip.press(LEFT)
    chip.press(UP)  # missed by the chip

    def on_read(reg):
        if reg == GPIO:
            chip.on_read = None
            chip.release(UP)  # after the read: raises a new interrupt

    chip.on_read = on_read
    dev.interrupt_event()
    assert events == [("LEFT", 0), ("UP", 0, 1), ("UP", 1, 1)]
    dev.interrupt_event()
    assert events == [("LEFT", 0), ("UP", 0, 1), ("UP", 1, 1)]


def test_soft_irq_during_registration_keeps_order(drv, dev, chip):
    """Same as above, with the registration made from main code and the
    soft IRQ of the UP release run at a jump of the dispatch."""
    events = []
    left = dpad_pin(drv, dev, LEFT)
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)

    def on_left(pin):
        events.append(("LEFT", pin.irq_level()))
        dev.interrupt_event()  # the soft IRQ of the UP release

    left.irq(on_left, BOTH)
    up.irq(recorder(events, "UP"), BOTH)
    chip.press(LEFT)
    chip.press(UP)  # missed by the chip

    def on_read(reg):
        if reg == GPIO:
            chip.on_read = None
            chip.release(UP)

    chip.on_read = on_read
    down.irq(recorder(events, "DOWN"), BOTH)
    assert events == [("LEFT", 0), ("UP", 0, 1), ("UP", 1, 1)]


def test_release_during_dispatch_comes_after_queued_press(drv, dev, chip):
    """DOWN is pending and LEFT is pressed but missed. The DOWN handler
    releases LEFT, then registers UP: the LEFT press, then its release."""
    events = []
    down = dpad_pin(drv, dev, DOWN)
    left = dpad_pin(drv, dev, LEFT)
    up = dpad_pin(drv, dev, UP)

    def on_down(pin):
        events.append(("DOWN", pin.irq_level()))
        chip.release(LEFT)
        up.irq(recorder(events, "UP"), BOTH)

    down.irq(on_down, BOTH)
    left.irq(recorder(events, "LEFT"), BOTH)
    chip.press(DOWN)
    chip.press(LEFT)  # missed by the chip
    dev.interrupt_event()
    assert events == [("DOWN", 0), ("LEFT", 0, 1), ("LEFT", 1, 1)]
    chip.press(LEFT)
    dev.interrupt_event()
    assert events[-1] == ("LEFT", 0, 0)
    assert len(events) == 4


def test_reregistration_in_handler_drops_queued_events(drv, dev, chip):
    """A tap before the new irq() call does not reach the new handler, even
    when its release is still queued by the service that is running."""
    first = []
    second = []
    btn = dpad_pin(drv, dev, UP)

    def on_first(pin):
        first.append(pin.irq_level())
        btn.irq(recorder(second, "second"), BOTH)

    btn.irq(on_first, BOTH)
    chip.press(UP)
    chip.release(UP)
    dev.interrupt_event()
    assert first == [0]
    assert second == []
    chip.press(UP)
    dev.interrupt_event()
    assert first == [0]
    assert second == [("second", 0, 0)]


def test_soft_irq_during_registration_dispatch_reports_new_pin(drv, dev, chip):
    """DOWN is pending when main code registers UP; the soft IRQ of an UP
    press runs in the DOWN handler. The press and the release of UP are
    both reported."""
    events = []
    down = dpad_pin(drv, dev, DOWN)
    up = dpad_pin(drv, dev, UP)

    def on_down(pin):
        events.append(("DOWN", pin.irq_level()))
        if pin.irq_level() == 0:
            chip.press(UP)
            dev.interrupt_event()

    down.irq(on_down, BOTH)
    chip.press(DOWN)
    up.irq(recorder(events, "UP"), BOTH)
    assert events == [("DOWN", 0), ("UP", 0, 0)]
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("DOWN", 0), ("UP", 0, 0), ("UP", 1, 1)]


def test_handler_exception_does_not_block_later_events(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)

    def handler(pin):
        events.append(pin.irq_level())
        if len(events) == 1:
            raise RuntimeError("handler")

    btn.irq(handler, BOTH)
    chip.press(UP)
    with pytest.raises(RuntimeError):
        dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == [0, 1]


def test_handler_exception_still_delivers_nested_events(drv, dev, chip):
    """The UP handler raises after a soft IRQ queued a DOWN press. That read
    already cleared the interrupt, so no later interrupt would deliver the
    press: the same service delivers it, then the exception reaches the
    caller."""
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)

    def on_up(pin):
        events.append(("UP", pin.irq_level()))
        chip.press(DOWN)
        dev.interrupt_event()  # soft IRQ at a jump of the handler
        raise RuntimeError("handler")

    up.irq(on_up, BOTH)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(UP)
    with pytest.raises(RuntimeError, match="handler"):
        dev.interrupt_event()
    assert events == [("UP", 0), ("DOWN", 0, 0)]
    assert chip.regs[INTF] == 0
    assert dev._head == dev._tail


def test_first_handler_exception_is_raised_after_all_events(drv, dev, chip):
    """Two handlers of the same read raise: both run, and the first
    exception reaches the caller once every event is delivered."""
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)

    def failing(name):
        def handler(pin):
            events.append((name, pin.irq_level()))
            raise RuntimeError(name)

        return handler

    up.irq(failing("UP"), BOTH)
    down.irq(failing("DOWN"), BOTH)
    chip.press(UP)
    chip.press(DOWN)  # missed by the chip, found in GPIO
    with pytest.raises(RuntimeError, match="UP"):
        dev.interrupt_event()
    assert events == [("UP", 0), ("DOWN", 0)]
    chip.release(UP)
    with pytest.raises(RuntimeError, match="UP"):
        dev.interrupt_event()
    assert events[-1] == ("UP", 1)


def test_many_services_during_a_slow_handler_lose_no_level(drv, dev, chip):
    """More nested services than the queue holds: the changes that found no
    room are read again from GPIO once the queue is empty, so the last
    reported level is the real one."""
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)
    taps = []

    def on_up(pin):
        events.append(("UP", pin.irq_level()))
        if not taps:
            for _ in range(20):
                taps.append(1)
                chip.press(DOWN)
                dev.interrupt_event()
                chip.release(DOWN)
                dev.interrupt_event()
            chip.press(DOWN)
            dev.interrupt_event()

    up.irq(on_up, BOTH)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(UP)
    dev.interrupt_event()
    downs = [e[1] for e in events if e[0] == "DOWN"]
    # Levels alternate and the last one is the real level: pressed.
    assert all(a != b for a, b in pairwise(downs))
    assert downs[0] == 0
    assert downs[-1] == 0
    assert dev._overflow == 0
    chip.release(DOWN)
    dev.interrupt_event()
    downs = [e[1] for e in events if e[0] == "DOWN"]
    assert all(a != b for a, b in pairwise(downs))
    assert downs[-1] == 1


# ----- Re-registration and reset -----


def test_switch_from_both_edges_to_falling_only(drv, dev, chip):
    events = []
    btn = dpad_pin(drv, dev, UP)
    btn.irq(recorder(events, "UP"), BOTH)
    btn.irq(recorder(events, "UP"), btn.IRQ_FALLING)
    chip.press(UP)
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("UP", 0, 0)]


def test_active_low_irq_defaults_to_both_edges(drv, dev, chip):
    pin_cls = drv.active_low_pin.MCP23009ActiveLowPin
    btn = pin_cls(dev, UP, pin_cls.IN, pin_cls.PULL_UP)
    events = []
    btn.irq(recorder(events, "UP"))
    chip.press(UP)
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == [("UP", 1, 1), ("UP", 0, 0)]


@pytest.mark.parametrize("args", [(None,), ()], ids=["irq(None)", "irq()"])
@pytest.mark.parametrize("cls_name", ["MCP23009Pin", "MCP23009ActiveLowPin"])
def test_irq_none_removes_the_handler(drv, dev, chip, cls_name, args):
    module = drv.pin if cls_name == "MCP23009Pin" else drv.active_low_pin
    pin_cls = getattr(module, cls_name)
    btn = pin_cls(dev, UP, pin_cls.IN, pin_cls.PULL_UP)
    old, new = [], []
    btn.irq(old.append)
    assert btn.irq(*args) is btn
    chip.press(UP)
    dev.interrupt_event()
    assert old == []
    # A handler registered afterwards works, and gets this pin.
    btn.irq(new.append)
    chip.release(UP)
    dev.interrupt_event()
    assert old == []
    assert new == [btn]


def test_soft_reset_forgets_enabled_pins(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    dev._soft_reset()
    down = dpad_pin(drv, dev, DOWN)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(DOWN)
    chip.press(UP)  # no longer watched
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]


def test_hardware_reset_forgets_enabled_pins(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    dev.reset()
    chip.regs[GPINTEN] = 0  # what the reset pulse does to the chip
    down = dpad_pin(drv, dev, DOWN)
    down.irq(recorder(events, "DOWN"), BOTH)
    chip.press(DOWN)
    chip.press(UP)  # no longer watched
    dev.interrupt_event()
    assert events == [("DOWN", 0, 0)]


# ----- watch_changes(): a callback the program does not replace -----


def dpad_input(dev, gp):
    const = importlib.import_module("mcp23009e.const")
    dev.setup(gp, const.MCP23009_DIR_INPUT, const.MCP23009_PULLUP)


def watched_chip(drv, dev, mask):
    """Set the pins of mask up as D-pad inputs and follow them with a watch."""
    events = []
    for gp in range(8):
        if mask >> gp & 1:
            dpad_input(dev, gp)
    dev.watch_changes(mask, lambda gpx, level: events.append((gpx, level)))
    return events


def test_watch_gets_events_beside_the_program_callbacks(drv, dev, chip):
    watched = watched_chip(drv, dev, (1 << UP) | (1 << DOWN))
    assert dev.watched() == (1 << UP) | (1 << DOWN)
    assert chip.regs[GPINTEN] == (1 << UP) | (1 << DOWN)
    levels = []
    dev.interrupt_on_change(UP, levels.append)  # does not replace the watch
    chip.press(UP)
    chip.release(UP)
    dev.interrupt_event()
    chip.press(DOWN)
    dev.interrupt_event()
    assert watched == [(UP, 0), (UP, 1), (DOWN, 0)]
    assert levels == [0, 1]


def test_program_registration_leaves_the_pending_event_to_the_watch(drv, dev, chip):
    watched = watched_chip(drv, dev, 1 << UP)
    falls = []
    chip.press(UP)  # pending when the program registers
    dev.interrupt_on_falling(UP, lambda: falls.append(1))
    dev.interrupt_event()
    assert watched == [(UP, 0)]
    assert falls == []  # a change made before the registration
    chip.release(UP)
    dev.interrupt_event()
    chip.press(UP)
    dev.interrupt_event()
    assert watched == [(UP, 0), (UP, 1), (UP, 0)]
    assert falls == [1]


def test_disable_keeps_a_watched_pin_enabled(drv, dev, chip):
    watched = watched_chip(drv, dev, 1 << DOWN)
    levels = []
    dev.interrupt_on_change(DOWN, levels.append)
    dev.disable_interrupt(DOWN)
    assert dev.watched() == 1 << DOWN
    assert chip.regs[GPINTEN] == 1 << DOWN
    chip.press(DOWN)
    dev.interrupt_event()
    assert watched == [(DOWN, 0)]
    assert levels == []


def test_watch_on_a_pin_of_the_program_keeps_its_callbacks(drv, dev, chip):
    events = []
    watched = []
    left = dpad_pin(drv, dev, LEFT)
    left.irq(recorder(events, "LEFT"), BOTH)
    chip.press(LEFT)  # pending when the watch starts: for the program only
    dev.watch_changes(1 << LEFT, lambda gpx, level: watched.append((gpx, level)))
    chip.release(LEFT)
    dev.interrupt_event()
    assert events == [("LEFT", 0, 1), ("LEFT", 1, 1)]
    assert watched == [(LEFT, 0), (LEFT, 1)]


def test_watch_removed_by_none_and_by_reset(drv, dev, chip):
    watched = watched_chip(drv, dev, 1 << RIGHT)
    dev.watch_changes(1 << RIGHT, None)
    assert dev.watched() == 0
    assert chip.regs[GPINTEN] == 1 << RIGHT  # stays enabled
    chip.press(RIGHT)
    dev.interrupt_event()
    assert watched == []
    dev.watch_changes(1 << RIGHT, lambda gpx, level: None)
    assert dev.watched() == 1 << RIGHT
    dev.reset()
    assert dev.watched() == 0
    dev.watch_changes(1 << RIGHT, lambda gpx, level: None)
    dev.power_off()
    assert dev.watched() == 0
    dev.watch_changes(1 << RIGHT, lambda gpx, level: None)
    dev._soft_reset()
    assert dev.watched() == 0


def test_watch_on_a_chip_held_in_reset_enables_nothing(drv, dev, chip):
    # A pin is enabled only when the chip answered: on a chip held in reset
    # by power_off(), watched() stays 0, so the owner of the watch sees it
    # is lost. Same as arduino-steami-lib.
    watched = []
    dev.power_off()
    chip.held = True
    with pytest.raises(OSError):
        dev.watch_changes(1 << LEFT, lambda gpx, level: watched.append((gpx, level)))
    assert dev.watched() == 0
    levels = []
    with pytest.raises(OSError):
        dev.interrupt_on_change(UP, levels.append)
    dev.power_on()
    chip.power_on_reset()
    chip.press(UP)
    dev.interrupt_event()
    assert levels == []  # UP was not enabled either
    dev.watch_changes(1 << LEFT, lambda gpx, level: watched.append((gpx, level)))
    assert dev.watched() == 1 << LEFT
    assert chip.regs[GPINTEN] == 1 << LEFT


def test_watch_error_is_raised_after_all_events(drv, dev, chip):
    def fail(gpx, level):
        raise ValueError("watch")

    levels = []
    dpad_input(dev, UP)
    dev.watch_changes(1 << UP, fail)
    dev.interrupt_on_change(UP, levels.append)
    chip.press(UP)
    chip.release(UP)
    with pytest.raises(ValueError, match="watch"):
        dev.interrupt_event()
    assert levels == [0, 1]


# ----- Bus errors (same as arduino-steami-lib #330) -----
#
# A registration reads INTCON, the pending interrupt and GPINTEN. A failed
# read must not leave the pin enabled, with a level it could not read, nor
# write a register it could not read. The registration raises OSError.


def test_registration_gpinten_read_error_keeps_other_pins(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    dpad_input(dev, DOWN)
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.interrupt_on_change(DOWN, lambda level: events.append(("DOWN", level)))
    chip.fail_read_regs = 0
    # UP is still enabled in the chip, DOWN is not.
    assert chip.regs[GPINTEN] == 1 << UP
    chip.press(DOWN)
    dev.interrupt_event()
    chip.press(UP)
    dev.interrupt_event()
    assert events == [("UP", 0, 0)]


def test_registration_interrupt_read_error_gives_no_false_event(drv, dev, chip):
    # The level of UP (released) cannot be read: the pin must not be enabled
    # with a stale level, which the next read would report as a release.
    levels = []
    dpad_input(dev, UP)
    chip.fail_read_regs = 1 << INTF
    with pytest.raises(OSError):
        dev.interrupt_on_change(UP, levels.append)
    chip.fail_read_regs = 0
    assert chip.regs[GPINTEN] == 0
    dev.interrupt_event()
    assert levels == []
    # Registering again works and takes the current level, without event.
    dev.interrupt_on_change(UP, levels.append)
    assert chip.regs[GPINTEN] == 1 << UP
    dev.interrupt_event()
    assert levels == []
    chip.press(UP)
    dev.interrupt_event()
    assert levels == [0]


def test_registration_intcon_read_error_writes_nothing(drv, dev, chip):
    dpad_input(dev, UP)
    chip.fail_read_regs = 1 << INTCON
    chip.log.clear()
    with pytest.raises(OSError):
        dev.interrupt_on_falling(UP, lambda: None)
    assert [entry for entry in chip.log if entry[0] == "w"] == []


def test_failed_reregistration_disables_pin(drv, dev, chip):
    events = []
    up = dpad_pin(drv, dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    chip.fail_read_regs = 1 << INTCAP
    with pytest.raises(OSError):
        dev.interrupt_on_rising(UP, lambda: events.append("RISE"))
    chip.fail_read_regs = 0
    chip.press(UP)
    dev.interrupt_event()
    chip.release(UP)
    dev.interrupt_event()
    assert events == []


def test_failed_registration_still_delivers_the_other_pins_events(drv, dev, chip):
    events = []
    down = dpad_pin(drv, dev, DOWN)
    down.irq(recorder(events, "DOWN"), BOTH)
    dpad_input(dev, UP)
    chip.press(DOWN)  # pending when UP is registered: read and cleared then
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.interrupt_on_change(UP, lambda level: events.append(("UP", level)))
    assert events == [("DOWN", 0, 0)]


def test_failed_watch_registration_leaves_the_pin_out(drv, dev, chip):
    # watched() tells the owner of the watch which pins to register again.
    dpad_input(dev, UP)
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.watch_changes(1 << UP, lambda gpx, level: None)
    chip.fail_read_regs = 0
    assert dev.watched() == 0
    dev.watch_changes(1 << UP, lambda gpx, level: None)
    assert dev.watched() == 1 << UP


def test_failed_watch_pin_does_not_stop_the_other_pins(drv, dev, chip):
    # Same as watchChanges() in arduino-steami-lib: every pin of mask is
    # tried, then the first error is raised. The pins are enabled from GP0:
    # the first one fails, the second one is still enabled.
    first, second = sorted((UP, DOWN))
    dpad_input(dev, first)
    dpad_input(dev, second)
    read = chip.readfrom_mem
    failures = [GPINTEN]

    def failing_read(addr, reg, nbytes, **kw):
        if reg in failures:
            failures.remove(reg)
            raise OSError(reg, "EIO")
        return read(addr, reg, nbytes, **kw)

    chip.readfrom_mem = failing_read
    watched = []
    with pytest.raises(OSError):
        dev.watch_changes((1 << first) | (1 << second), lambda gpx, level: watched.append(gpx))
    assert dev.watched() == 1 << second
    assert chip.regs[GPINTEN] == 1 << second
    chip.press(second)
    dev.interrupt_event()
    assert watched == [second]


def test_watch_handler_error_does_not_stop_the_other_pins(drv, dev, chip):
    # A handler of another pin, called for its pending event while the watch
    # enables its first pin, raises: the second pin is still enabled, then
    # the error is raised.
    def fail(level):
        raise ValueError("left")

    dpad_input(dev, LEFT)
    dpad_input(dev, UP)
    dpad_input(dev, DOWN)
    dev.interrupt_on_change(LEFT, fail)
    chip.press(LEFT)
    with pytest.raises(ValueError, match="left"):
        dev.watch_changes((1 << UP) | (1 << DOWN), lambda gpx, level: None)
    assert dev.watched() == (1 << UP) | (1 << DOWN)


def test_failed_registration_on_a_watched_pin_shows_it_lost(drv, dev, chip):
    watched = watched_chip(drv, dev, 1 << UP)
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.interrupt_on_change(UP, lambda level: None)
    chip.fail_read_regs = 0
    assert dev.watched() == 0
    chip.press(UP)
    dev.interrupt_event()
    assert watched == []


def test_disable_read_error_still_clears_the_callbacks(drv, dev, chip):
    levels = []
    falls = []
    dpad_input(dev, UP)
    dpad_input(dev, DOWN)
    dev.interrupt_on_change(UP, lambda level: None)
    dev.interrupt_on_change(DOWN, levels.append)
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.disable_interrupt(DOWN)
    chip.fail_read_regs = 0
    assert chip.regs[GPINTEN] & (1 << UP)
    # The change callback of DOWN is gone: registering a falling callback
    # does not bring it back.
    dev.interrupt_on_falling(DOWN, lambda: falls.append(1))
    chip.press(DOWN)
    dev.interrupt_event()
    assert levels == []
    assert falls == [1]


def test_disable_tries_every_register_then_raises(drv, dev, chip):
    # Same as sendDisableInterrupt() in arduino-steami-lib: a register that
    # cannot be read is not written, the other two are still cleared.
    dpad_input(dev, UP)
    dev.interrupt_on_change(UP, lambda level: None)
    chip.regs[INTCON] |= 1 << UP
    chip.regs[DEFVAL] |= 1 << UP
    chip.fail_read_regs = 1 << GPINTEN
    with pytest.raises(OSError):
        dev.disable_interrupt(UP)
    chip.fail_read_regs = 0
    assert chip.regs[GPINTEN] == 1 << UP  # could not be read: not written
    assert chip.regs[INTCON] & (1 << UP) == 0
    assert chip.regs[DEFVAL] & (1 << UP) == 0


def test_disable_raises_the_first_bus_error(drv, dev, chip):
    dpad_input(dev, UP)
    dev.interrupt_on_change(UP, lambda level: None)
    chip.regs[DEFVAL] |= 1 << UP
    read = chip.readfrom_mem

    def failing_read(addr, reg, nbytes, **kw):
        if reg in (INTCON, GPINTEN):
            raise OSError(reg, "EIO")
        return read(addr, reg, nbytes, **kw)

    chip.readfrom_mem = failing_read
    with pytest.raises(OSError) as info:
        dev.disable_interrupt(UP)
    assert info.value.args[0] == GPINTEN  # GPINTEN is tried first
    chip.readfrom_mem = read
    assert chip.regs[DEFVAL] & (1 << UP) == 0


# With an interrupt pin, the soft IRQ reads the chip. A failed read leaves
# the chip interrupt set: INT stays asserted and gives no new edge. The read
# is tried again by a one-shot soft timer, until one works (#520): after
# 10 ms, then twice as long after each failure, up to 1 s.

RETRY_PERIODS = [10, 20, 40, 80, 160, 320, 640, 1000, 1000, 1000]


class FakeSoftTimer:
    """machine.Timer(-1): a soft timer fired by the test. init() arms it
    again and replaces the earlier period, as on MicroPython."""

    ONE_SHOT = 0
    PERIODIC = 1
    created = []
    periods = []

    def __init__(self, timer_id=-1, mode=PERIODIC, period=-1, callback=None):
        assert timer_id == -1
        self.active = False
        FakeSoftTimer.created.append(self)
        if callback is not None:
            self.init(mode=mode, period=period, callback=callback)

    def init(self, mode=PERIODIC, period=-1, callback=None):
        self.mode = mode
        self.period = period
        self.callback = callback
        self.active = True
        FakeSoftTimer.periods.append(period)

    def deinit(self):
        self.active = False


class SoftTimers:
    """The soft timers the driver made, and the period of each arming."""

    def __init__(self):
        FakeSoftTimer.created = []
        FakeSoftTimer.periods = []

    @property
    def periods(self):
        return FakeSoftTimer.periods

    def active(self):
        return [timer for timer in FakeSoftTimer.created if timer.active]

    def fire(self):
        (timer,) = self.active()
        assert timer.mode == FakeSoftTimer.ONE_SHOT
        timer.active = False
        timer.callback(timer)


@pytest.fixture
def timers(drv, monkeypatch):
    monkeypatch.setattr(sys.modules["machine"], "Timer", FakeSoftTimer, raising=False)
    return SoftTimers()


@pytest.fixture
def int_pin(drv):
    return FakePin(1)


@pytest.fixture
def irq_dev(drv, chip, int_pin):
    return drv.MCP23009E(chip, ADDR, reset_pin=FakePin(0), interrupt_pin=int_pin)


def soft_irq(pin):
    """Run the handler the driver set on its interrupt pin, as the board does."""
    handler, _, _ = pin._irq
    handler(pin)


def failed_soft_irq(drv, irq_dev, chip, int_pin, events):
    """An UP press whose soft IRQ read fails: the retry timer is armed."""
    up = dpad_pin(drv, irq_dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    chip.press(UP)
    chip.fail_reads = True
    soft_irq(int_pin)  # the error is not raised to the scheduler


def test_failed_irq_read_is_retried(drv, irq_dev, chip, int_pin, timers):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    assert events == []
    assert chip.regs[INTF] == 1 << UP  # INT still asserted
    assert timers.periods == [10]
    chip.fail_reads = False
    # No new edge: the retry comes from the timer alone.
    timers.fire()
    assert events == [("UP", 0, 0)]
    assert chip.regs[INTF] == 0
    assert timers.periods == [10]  # the read worked: no new retry
    assert timers.active() == []


def test_irq_retry_delay_doubles_up_to_one_second(drv, irq_dev, chip, int_pin, timers):
    # No limit on the number of tries: the read works once the bus is back.
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    for _ in range(len(RETRY_PERIODS) - 1):
        timers.fire()
    assert timers.periods == RETRY_PERIODS
    assert events == []
    chip.fail_reads = False
    timers.fire()
    assert events == [("UP", 0, 0)]
    assert timers.active() == []
    assert len(timers.periods) == len(RETRY_PERIODS)


def test_irq_retry_delay_back_to_10ms_after_a_success(drv, irq_dev, chip, int_pin, timers):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    for _ in range(4):
        timers.fire()
    assert timers.periods == RETRY_PERIODS[:5]
    chip.fail_reads = False
    timers.fire()
    chip.release(UP)
    chip.fail_reads = True
    soft_irq(int_pin)
    assert timers.periods[-1] == 10
    chip.fail_reads = False
    timers.fire()
    assert events == [("UP", 0, 0), ("UP", 1, 1)]


def test_irq_retry_delay_back_to_10ms_after_a_program_read(
    drv, irq_dev, chip, int_pin, timers
):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    timers.fire()
    timers.fire()
    assert timers.periods == [10, 20, 40]
    chip.fail_reads = False
    irq_dev.interrupt_event()
    chip.release(UP)
    chip.fail_reads = True
    soft_irq(int_pin)
    assert timers.periods[-1] == 10


def test_irq_retry_after_another_read_reads_nothing(drv, irq_dev, chip, int_pin, timers):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    chip.fail_reads = False
    irq_dev.interrupt_event()  # a read of the program cleared the interrupt
    assert events == [("UP", 0, 0)]
    chip.log.clear()
    timers.fire()
    assert chip.log == []
    assert events == [("UP", 0, 0)]


def test_irq_retries_make_a_single_chain(drv, irq_dev, chip, int_pin, timers):
    # A retry is armed, a program read works, then another soft IRQ read
    # fails before the timer runs: one timer only, not two chains.
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    chip.fail_reads = False
    irq_dev.interrupt_event()
    chip.release(UP)
    chip.fail_reads = True
    soft_irq(int_pin)
    assert len(timers.active()) == 1
    assert len(FakeSoftTimer.created) == 1
    timers.fire()
    assert len(timers.active()) == 1
    chip.fail_reads = False
    timers.fire()
    assert timers.active() == []
    assert events == [("UP", 0, 0), ("UP", 1, 1)]


def test_irq_retry_stops_at_power_off(drv, irq_dev, chip, int_pin, timers):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    irq_dev.power_off()
    chip.held = True
    assert timers.active() == []


def test_irq_retry_stops_at_reset(drv, irq_dev, chip, int_pin, timers):
    events = []
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    timers.fire()
    irq_dev.reset()
    assert timers.active() == []
    # The delay starts again at 10 ms.
    chip.fail_reads = False
    up = dpad_pin(drv, irq_dev, UP)
    up.irq(recorder(events, "UP"), BOTH)
    chip.release(UP)
    chip.fail_reads = True
    soft_irq(int_pin)
    assert timers.periods[-1] == 10


def test_irq_retry_stops_when_the_last_pin_is_disabled(drv, irq_dev, chip, int_pin, timers):
    events = []
    down = dpad_pin(drv, irq_dev, DOWN)
    down.irq(recorder(events, "DOWN"), BOTH)
    failed_soft_irq(drv, irq_dev, chip, int_pin, events)
    chip.fail_reads = False
    irq_dev.disable_interrupt(UP)
    assert len(timers.active()) == 1  # DOWN is still enabled
    irq_dev.disable_interrupt(DOWN)
    assert timers.active() == []


def test_handler_oserror_in_the_soft_irq_is_raised_without_retry(
    drv, irq_dev, chip, int_pin, timers
):
    # The read worked: an OSError of a callback is the program's error.
    def handler(pin):
        raise OSError(5, "callback")

    up = dpad_pin(drv, irq_dev, UP)
    up.irq(handler, BOTH)
    chip.press(UP)
    with pytest.raises(OSError, match="callback"):
        soft_irq(int_pin)
    assert chip.regs[INTF] == 0
    assert timers.periods == []


def overflowing_handler(dev, chip, events):
    """UP handler that reads the chip more times than the queue holds, then
    breaks the bus: the read that follows the overflow fails."""

    def on_up(pin):
        events.append(("UP", pin.irq_level()))
        if len(events) == 1:
            for _ in range(10):
                chip.press(DOWN)
                dev.interrupt_event()
                chip.release(DOWN)
                dev.interrupt_event()
            chip.press(DOWN)
            dev.interrupt_event()
            chip.fail_reads = True

    return on_up


def test_failed_read_after_overflow_is_retried_in_the_soft_irq(
    drv, irq_dev, chip, int_pin, timers
):
    events = []
    up = dpad_pin(drv, irq_dev, UP)
    down = dpad_pin(drv, irq_dev, DOWN)
    up.irq(overflowing_handler(irq_dev, chip, events), BOTH)
    down.irq(lambda pin: events.append(("DOWN", pin.irq_level())), BOTH)
    chip.press(UP)
    soft_irq(int_pin)  # the error of the read after the overflow is not raised
    assert irq_dev._overflow == 1
    assert timers.periods == [10]
    chip.fail_reads = False
    timers.fire()
    assert irq_dev._overflow == 0
    assert timers.active() == []
    downs = [e[1] for e in events if e[0] == "DOWN"]
    assert all(a != b for a, b in pairwise(downs))
    assert downs[-1] == 0  # the real level: pressed


def test_failed_read_after_overflow_is_read_again_by_the_next_call(drv, dev, chip):
    # Without an interrupt pin, the program's next read reads again.
    events = []
    up = dpad_pin(drv, dev, UP)
    down = dpad_pin(drv, dev, DOWN)
    up.irq(overflowing_handler(dev, chip, events), BOTH)
    down.irq(lambda pin: events.append(("DOWN", pin.irq_level())), BOTH)
    chip.press(UP)
    dev.interrupt_event()
    assert dev._overflow == 1
    chip.fail_reads = False
    dev.interrupt_event()
    assert dev._overflow == 0
    downs = [e[1] for e in events if e[0] == "DOWN"]
    assert all(a != b for a, b in pairwise(downs))
    assert downs[-1] == 0
