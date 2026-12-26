"""Tests of the PC client of the Jacdac module emulator, with a fake transport."""

import json
import os
import threading
import time

import pytest

from tests.runner import jacdac_emulator as client_module
from tests.runner.jacdac_emulator import EmulatorError, JacdacEmulator

READY = b'READY {"protocol": 1}\r\n'
# With the native code: without it the board needs 50 ms to acknowledge an LED strip frame.
SOURCES = {
    "jacdac.py",
    "jacdac_byteport.py",
    "jacdac_port_stm32wb.py",
    "jacdac_native.py",
    "jacdac_model.py",
    "emulator_core.py",
    "jacdac_emulator.py",
}


class FakeSerial:
    """Scripted serial port: bytes written are given to a responder."""

    def __init__(self, responder):
        self.incoming = b""
        self.written = []
        self.responder = responder
        self.closed = threading.Event()

    def inWaiting(self):  # noqa: N802 (same name as pyserial)
        return len(self.incoming)

    def read(self, n):
        data, self.incoming = self.incoming[:n], self.incoming[n:]
        return data

    def close(self):
        self.closed.set()

    def write(self, data):
        self.written.append(data)
        self.responder(self, data)


class FakeTransport:
    """Stands in for mpremote's SerialTransport and records the calls."""

    def __init__(self, responder, on_exec=None):
        self.serial = FakeSerial(responder)
        self.on_exec = on_exec
        self.calls = []
        self.mounted_files = None

    def enter_raw_repl(self):
        self.calls.append("enter_raw_repl")

    def mount_local(self, path):
        self.mounted_files = set(os.listdir(path))
        self.mount_path = path
        self.calls.append("mount_local")

    def exec_raw_no_follow(self, command):
        self.calls.append(("exec", command))
        if self.on_exec:
            self.on_exec(self.serial)

    def umount_local(self):
        self.calls.append("umount_local")

    def close(self):
        self.calls.append("close")


def micropython_responder(serial, data):
    """Board side once the program runs: answer commands line by line."""
    for line in data.decode().splitlines():
        if line == "hello":
            serial.incoming += b'OK {"protocol": 1, "impl": "micropython"}\r\n'
        elif line == "plug keycap":
            serial.incoming += b'LOG plugged\r\nOK {"id": "0123456789abcdef"}\r\n'
        elif line == "bad":
            serial.incoming += b"ERR unknown command\r\n"
        elif line == "turn aa 3":
            serial.incoming += b'OK {"position": 3}\r\n'


def silent_until_exec(serial, data):
    """Plain REPL before the program starts: nothing useful comes back."""
    if data == b"\nhello\n":
        serial.incoming += b">>> hello\r\nNameError: name 'hello' isn't defined\r\n"


def make_client(transports, **kw):
    def factory(port):
        t = transports.pop(0)
        factory.made.append(t)
        return t

    factory.made = []
    return JacdacEmulator("/dev/null", transport_factory=factory, **kw), factory


def board_transport():
    state = {"running": False}

    def responder(serial, data):
        if state["running"]:
            micropython_responder(serial, data)
        else:
            silent_until_exec(serial, data)

    def on_exec(serial):
        state["running"] = True
        serial.incoming += b"MicroPython v1.x banner\r\nLOG booting\r\n" + READY

    return FakeTransport(responder, on_exec)


def test_start_waits_for_ready_and_ignores_banner():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    assert t.calls == [
        "enter_raw_repl",
        "mount_local",
        ("exec", "import jacdac_emulator\njacdac_emulator.run()"),
    ]
    assert t.mounted_files == SOURCES
    assert client.command("hello")["impl"] == "micropython"
    client.stop()


def test_start_skips_upload_for_arduino():
    def responder(serial, data):
        if data == b"\nhello\n":
            serial.incoming += b'ERR empty command\r\nOK {"protocol": 1, "impl": "arduino"}\r\n'

    t = FakeTransport(responder)
    client, _ = make_client([t])
    client.start()
    assert t.calls == []
    client.stop()
    assert t.serial.closed.is_set()


def test_start_ready_timeout_reports_recent_lines():
    def boom(serial):
        serial.incoming += b"Traceback boom\r\n"

    t = FakeTransport(silent_until_exec, on_exec=boom)
    client, _ = make_client([t])
    with pytest.raises(EmulatorError, match="Traceback boom"):
        client.start(timeout=0.2)


def test_command_returns_json():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    assert client.command("plug keycap") == {"id": "0123456789abcdef"}
    assert client.plug("keycap") == "0123456789abcdef"
    client.stop()


def test_helpers_format_commands():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    assert client.turn("aa", 3) == 3
    sent = b"".join(t.serial.written)
    assert b"turn aa 3\n" in sent
    client.stop()


def test_err_raises_with_message():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    with pytest.raises(EmulatorError, match="unknown command"):
        client.command("bad")
    client.stop()


def test_timeout_raises():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    with pytest.raises(EmulatorError, match="nothing-here"):
        client.command("nothing-here", timeout=0.1)
    client.stop()


def test_stop_then_start_again_reaches_ready():
    t1, t2 = board_transport(), board_transport()
    client, factory = make_client([t1, t2])
    client.start()
    folder = t1.mount_path
    client.stop()
    assert t1.serial.written[-1] == b"\x03\x03"
    assert t1.serial.closed.is_set()
    assert "umount_local" not in t1.calls
    assert not os.path.exists(folder)
    client.stop()  # idempotent
    client.start()
    assert factory.made == [t1, t2]
    assert t2.mounted_files == SOURCES
    assert client.command("hello")["impl"] == "micropython"
    client.stop()


def test_json_roundtrip_dict_helpers():
    t = board_transport()

    def answer_x(serial, data):
        serial.incoming += b"OK " + json.dumps({"x": 1}).encode() + b"\r\n"

    t.serial.responder = answer_x
    client, _ = make_client([t])
    client.start()
    assert client.state("aa") == {"x": 1}
    assert client.stats() == {"x": 1}
    client.stop()


class Wrapper:
    """Like SerialIntercept: close() and the other attributes go through a wrapper."""

    def __init__(self, serial):
        object.__setattr__(self, "orig_serial", serial)

    def __setattr__(self, name, value):
        setattr(self.orig_serial, name, value)

    def close(self):
        pass  # the wrapper must not be what stop() relies on

    def __getattr__(self, name):
        return getattr(self.orig_serial, name)


def test_stop_closes_underlying_port_not_the_mount_wrapper():
    t = board_transport()
    raw = t.serial
    original_mount = t.mount_local

    def mount(path):
        original_mount(path)
        t.serial = Wrapper(raw)

    t.mount_local = mount
    client, _ = make_client([t])
    client.start()
    client.stop()
    assert raw.closed.is_set()
    assert "umount_local" not in t.calls


def test_start_watchdog_unblocks_a_hung_exec():
    holder = {}

    def hang(serial):
        serial.closed.wait(10)
        raise OSError("port closed")

    t = FakeTransport(silent_until_exec, on_exec=hang)
    original_mount = t.mount_local

    def mount(path):
        original_mount(path)
        holder["folder"] = path

    t.mount_local = mount
    client, _ = make_client([t], watchdog_margin=0.1)
    began = time.monotonic()
    with pytest.raises(EmulatorError, match="hung"):
        client.start(timeout=0.1)
    assert time.monotonic() - began < 3
    assert not os.path.exists(holder["folder"])
    assert t.serial.closed.is_set()


def test_probe_starts_with_a_line_end():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    assert t.serial.written[0] == b"\nhello\n"
    client.stop()


class ArduinoBoard:
    """A flashed emulator: keeps its line buffer across port openings.

    It does not even drop 0x03 (the spec says it should): the probe's leading line end alone
    must get `hello` through after the "\\x03\\x03" left by stop().
    """

    def __init__(self):
        self.rest = b""
        self.lines = []

    def responder(self, serial, data):
        parts = (self.rest + data).split(b"\n")
        self.rest = parts.pop()
        for line in parts:
            self.lines.append(line)
            if line == b"hello":
                serial.incoming += b'OK {"protocol": 1, "impl": "arduino"}\r\n'
            else:
                serial.incoming += b"ERR unknown command " + line + b"\r\n"

    def transport(self):
        return FakeTransport(self.responder)


def test_arduino_is_found_again_after_stop():
    board = ArduinoBoard()
    t1, t2 = board.transport(), board.transport()
    client, _ = make_client([t1, t2])
    client.start()
    client.stop()  # leaves "\x03\x03" without a line end on the Arduino side
    client.start()
    assert t2.calls == []  # found by the probe: no upload
    assert client.command("hello")["impl"] == "arduino"
    client.stop()


def test_late_answer_does_not_shift_the_next_one():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    with pytest.raises(EmulatorError, match="slow"):
        client.command("slow", timeout=0.05)
    t.serial.incoming += b'OK {"late": true}\r\n'  # the answer to "slow", too late
    assert client.command("hello")["impl"] == "micropython"
    assert client.command("turn aa 3") == {"position": 3}
    client.stop()


def test_malformed_ok_raises_emulator_error_with_the_line():
    t = board_transport()
    client, _ = make_client([t])
    client.start()

    def broken(serial, data):
        serial.incoming += b"OK {broken\r\n"

    t.serial.responder = broken
    with pytest.raises(EmulatorError, match=r"OK \{broken"):
        client.command("stats")
    client.stop()


class NoisySerial(FakeSerial):
    """A board that never stops writing."""

    def inWaiting(self):  # noqa: N802 (same name as pyserial)
        return 64

    def read(self, n):
        return b"." * n


def test_start_drain_is_bounded_in_time(monkeypatch):
    monkeypatch.setattr(client_module, "DRAIN_TIMEOUT", 0.1)
    t = FakeTransport(silent_until_exec)
    t.serial = NoisySerial(silent_until_exec)
    client, _ = make_client([t], watchdog_margin=0.1)
    began = time.monotonic()
    with pytest.raises(EmulatorError):
        client.start(timeout=0.2)
    assert time.monotonic() - began < 3


EXACT = {
    "reset": {},
    "plug keycap": {"id": "ee01000000000001"},
    "plug keycap 0102030405060708": {"id": "0102030405060708"},
    "unplug aa": {},
    "replug aa": {},
    "replug aa cold": {},
    "restart aa": {},
    "press aa": {},
    "release aa": {},
    "click aa 1": {},
    "click aa 3": {},
    "turn aa -2": {"position": -2},
    "level aa 42.5": {},
    "magnet aa in": {},
    "magnet aa out": {},
    "mute aa ack": {},
    "climate aa 22.5 40": {},
    "distance aa 150": {},
    "force aa 0 0 -1": {},
    "gesture aa shake": {"told": True},
    "power aa overload": {},
    "state aa": {"kind": "keycap"},
    "stats": {"frames": 1},
    "after 300 release aa": {},
}


def exact_responder(serial, data):
    """Answers only the expected command texts, so a helper that formats badly fails."""
    for line in data.decode().splitlines():
        if line in EXACT:
            serial.incoming += b"OK " + json.dumps(EXACT[line]).encode() + b"\r\n"
        else:
            serial.incoming += b"ERR unexpected command " + line.encode() + b"\r\n"


def test_helpers_send_the_exact_command_text():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    t.serial.responder = exact_responder
    client.reset()
    assert client.plug("keycap") == "ee01000000000001"
    assert client.plug("keycap", "0102030405060708") == "0102030405060708"
    client.unplug("aa")
    client.replug("aa")
    client.replug("aa", cold=True)
    client.restart("aa")
    client.press("aa")
    client.release("aa")
    client.click("aa")
    client.click("aa", 3)
    assert client.turn("aa", -2) == -2
    client.level("aa", 42.5)
    client.magnet("aa", True)
    client.magnet("aa", False)
    client.mute("aa", "ack")
    client.climate("aa", 22.5, 40)
    client.distance("aa", 150)
    client.force("aa", 0, 0, -1)
    assert client.gesture("aa", "shake") is True
    client.power("aa", "overload")
    assert client.state("aa") == {"kind": "keycap"}
    assert client.stats() == {"frames": 1}
    client.after(300, "release aa")
    client.stop()


class StreamingBridge:
    """Stands in for MpremoteBridge.run_raw_script_streaming: prints scripted lines."""

    def __init__(self, lines):
        self.lines = lines

    def run_raw_script_streaming(self, script, on_line, mount_dir=None, timeout=None):
        for line in self.lines:
            on_line(line)
        return True


def test_scenario_run_fails_when_a_sync_never_comes():
    from tests.test_jacdac_emulated_hardware import run as scenario_run

    called = []
    result, _ = scenario_run(StreamingBridge(["SYNC go"]), "", {"go": lambda: called.append(1)})
    assert result is True and called == [1]
    with pytest.raises(AssertionError, match="never printed SYNC \\['late'\\]"):
        scenario_run(StreamingBridge(["SYNC go"]), "", {"go": lambda: None, "late": lambda: None})


def physical_arduino_responder(serial, data):
    if data == b"\nhello\n":
        serial.incoming += b'OK {"protocol": 1, "impl": "arduino", "physical": true}\r\n'
    elif data == b"physical on\n":
        serial.incoming += b"OK {}\r\n"
    elif data == b"physical\n":
        serial.incoming += b'OK {"on": true, "frames": 3}\r\n'


def test_start_keeps_the_capabilities_of_the_hello_answer():
    t = FakeTransport(physical_arduino_responder)
    client, _ = make_client([t])
    assert client.capabilities == {}
    client.start()
    assert client.capabilities["physical"] is True
    client.stop()


def test_capabilities_are_empty_for_the_uploaded_emulator():
    t = board_transport()
    client, _ = make_client([t])
    client.start()
    assert not client.capabilities.get("physical")
    client.stop()


def test_capabilities_are_cleared_by_stop():
    t = FakeTransport(physical_arduino_responder)
    client, _ = make_client([t])
    client.start()
    client.stop()
    assert client.capabilities == {}


def test_physical_sends_its_arguments_and_returns_the_answer():
    t = FakeTransport(physical_arduino_responder)
    client, _ = make_client([t])
    client.start()
    assert client.physical("on") == {}
    assert client.physical() == {"on": True, "frames": 3}
    assert b"physical on\n" in t.serial.written
    assert b"physical\n" in t.serial.written
    client.stop()
