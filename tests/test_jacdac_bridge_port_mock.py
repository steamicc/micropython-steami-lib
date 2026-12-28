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
    def start(bridge):
        # None: the import fails, as on a firmware without the module.
        monkeypatch.setitem(sys.modules, "_jacdac_bridge", bridge)
        clock = FakeClock()
        load_jacdac(clock=clock)
        line = FakeLine(clock)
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
