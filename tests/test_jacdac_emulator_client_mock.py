"""Tests of the PC client of the Jacdac module emulator, with a fake transport."""

import json
import os
import threading
import time

import pytest

from tests.runner.jacdac_emulator import EmulatorError, JacdacEmulator

READY = b'READY {"protocol": 1}\r\n'
SOURCES = {"jacdac.py", "jacdac_model.py", "emulator_core.py", "jacdac_emulator.py"}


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
    if data == b"hello\n":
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
        if data == b"hello\n":
            serial.incoming += b'OK {"protocol": 1, "impl": "arduino"}\r\n'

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
