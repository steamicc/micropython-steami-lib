"""The port of the STeaMi gives the frames of the line to the C module _jacdac_bridge."""

import sys
import types

import pytest

from tests.fake_machine.jacdac_line import (
    FakeClock,
    FakeLine,
    cleanup_jacdac,
    frame,
    load_jacdac,
)

DEVICE = bytes.fromhex("0102030405060708")
FIRST = frame(DEVICE, 0x00, 1, 0x1101, b"\x2a\x00")
SECOND = frame(DEVICE, 0x00, 2, 0x1101, b"\x01\x02\x03\x04\x05")


class FakeBridge(types.ModuleType):
    def __init__(self):
        super().__init__("_jacdac_bridge")
        self.calls = []

    def start(self):
        self.calls.append("start")

    def log(self, buf, n):
        self.calls.append(bytes(buf[:n]))


@pytest.fixture
def start_port(monkeypatch):
    def start(bridge, native=True, **options):
        # None: the import fails, as on a firmware without the module.
        monkeypatch.setitem(sys.modules, "_jacdac_bridge", bridge)
        clock = FakeClock()
        load_jacdac(native=native, clock=clock)
        line = FakeLine(clock, **options)
        module = sys.modules["jacdac_port_stm32wb"]
        monkeypatch.setattr(module, "UART", lambda *_, **__: line.uart)
        monkeypatch.setattr(module, "Pin", type("Pin", (module.Pin,), {"__new__": _new_pin(line)}))
        port = module.Port()
        port.start()
        return line, port

    yield start
    cleanup_jacdac()


def _new_pin(line):
    return lambda cls, *_, **__: line.tx


def test_each_frame_is_given_once_in_order_mock(start_port):
    bridge = FakeBridge()
    line, port = start_port(bridge)
    line.inject(FIRST)
    line.inject(SECOND)
    buf = bytearray(252)
    assert [port.poll(buf), port.poll(buf), port.poll(buf)] == [len(FIRST), len(SECOND), 0]
    assert bridge.calls == ["start", FIRST, SECOND]


def test_the_library_still_reads_the_frame_mock(start_port):
    line, port = start_port(FakeBridge())
    line.inject(FIRST)
    buf = bytearray(252)
    assert bytes(buf[: port.poll(buf)]) == FIRST


def test_a_firmware_without_the_module_mock(start_port):
    line, port = start_port(None)
    line.inject(FIRST)
    buf = bytearray(252)
    assert port.poll(buf) == len(FIRST)


@pytest.mark.parametrize("background", [False, True])
def test_a_frame_sent_is_given_once_mock(start_port, background):
    """The board does not hear it: its interrupts are off meanwhile."""
    bridge = FakeBridge()
    _, port = start_port(bridge, echo=False)
    assert port.send(FIRST, background) is not False
    port.poll(bytearray(252))
    assert bridge.calls == ["start", FIRST]


def test_a_background_frame_without_native_code_is_given_once_mock(start_port):
    """The interrupts stay on: the board hears its frame."""
    bridge = FakeBridge()
    line, port = start_port(bridge, native=False)
    port.send(FIRST, True)
    line.clock.sleep_ms(10)
    port.poll(bytearray(252))
    assert bridge.calls == ["start", FIRST]


def test_a_frame_held_by_a_busy_line_is_not_given_mock(start_port, monkeypatch):
    bridge = FakeBridge()
    _, port = start_port(bridge, echo=False)
    monkeypatch.setattr(sys.modules["jacdac_port_stm32wb"], "start", lambda *_: False)
    assert port.send(FIRST) is False
    assert bridge.calls == ["start"]
