"""PC client of the Jacdac module emulator (text commands over the USB serial port)."""

import contextlib
import json
import shutil
import tempfile
import time
from collections import deque
from pathlib import Path

# Root of the project
PROJECT_ROOT = Path(__file__).parent.parent.parent

# Sources the board program needs, flat at the root of the mounted folder.
SOURCES = (
    PROJECT_ROOT / "lib" / "jacdac" / "jacdac.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "jacdac_model.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "emulator_core.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "jacdac_emulator.py",
)

RUN_COMMAND = "import jacdac_emulator\njacdac_emulator.run()"
KEPT_PREFIXES = ("READY ", "OK ", "ERR ")
HELLO_TIMEOUT = 0.5
POLL_INTERVAL = 0.002


class EmulatorError(Exception):
    """The emulator answered ERR, did not answer, or did not start."""


def _default_transport(port):
    from mpremote.transport_serial import SerialTransport

    return SerialTransport(port, baudrate=115200)


class JacdacEmulator:
    """Drives a Jacdac module emulator over its serial port.

    The MicroPython emulator is uploaded by mounting a temporary folder in the raw REPL;
    an already flashed (Arduino) emulator is detected with `hello` and left alone.

    Args:
        port: serial port of the emulator board.
        transport_factory: callable taking the port and returning a transport with mpremote's
            SerialTransport interface (tests inject a fake one).
    """

    def __init__(self, port, transport_factory=None):
        self.port = port
        self._factory = transport_factory or _default_transport
        self._transport = None
        self._folder = None
        self._mounted = False
        self._buffer = b""
        self._lines = deque()  # kept lines (READY / OK / ERR) not yet consumed
        self._recent = deque(maxlen=8)  # ignored lines, for error messages

    # -- low level ----------------------------------------------------------------

    def _pump(self):
        """Read what is available and sort the complete lines.

        Reading goes through `transport.serial`, and only after `inWaiting()`: once a folder
        is mounted this is mpremote's SerialIntercept, which serves the board's file
        requests while checking for input, and whose read() blocks until it has the bytes.
        """
        serial = self._transport.serial
        n = serial.inWaiting()
        if n <= 0:
            return False
        self._buffer += serial.read(n)
        while b"\n" in self._buffer:
            raw, self._buffer = self._buffer.split(b"\n", 1)
            line = raw.decode("utf-8", errors="replace").strip("\r\n")
            if line.startswith(KEPT_PREFIXES):
                self._lines.append(line)
            elif line:
                self._recent.append(line)
        return True

    def _next_line(self, prefix, timeout):
        """Return the next kept line, or None on timeout. `prefix` filters the kept ones."""
        deadline = time.monotonic() + timeout
        while True:
            while self._lines:
                line = self._lines.popleft()
                if line.startswith(prefix):
                    return line
                self._recent.append(line)
            if time.monotonic() >= deadline:
                return None
            if not self._pump():
                time.sleep(POLL_INTERVAL)

    def _recent_text(self):
        return " | ".join(self._recent) if self._recent else "(none)"

    def _drain(self):
        while self._pump():
            pass
        self._buffer = b""
        self._lines.clear()

    # -- lifecycle ----------------------------------------------------------------

    def start(self, timeout=20.0):
        """Open the port and make sure the emulator is running and ready."""
        if self._transport is not None:
            raise EmulatorError("already started")
        self._recent.clear()
        self._buffer = b""
        self._lines.clear()
        self._transport = self._factory(self.port)
        try:
            self._transport.serial.write(b"hello\n")
            line = self._next_line("OK ", HELLO_TIMEOUT)
            if line is not None:
                try:
                    if json.loads(line[3:]).get("impl") == "arduino":
                        return
                except ValueError:
                    pass
            self._drain()
            self._upload_and_run(timeout)
        except BaseException:
            self.stop()
            raise

    def _upload_and_run(self, timeout):
        self._folder = Path(tempfile.mkdtemp(prefix="jacdac_emulator_"))
        for source in SOURCES:
            shutil.copy(source, self._folder / source.name)
        self._transport.enter_raw_repl()
        self._transport.mount_local(str(self._folder))
        self._mounted = True
        self._transport.exec_raw_no_follow(RUN_COMMAND)
        if self._next_line("READY ", timeout) is None:
            raise EmulatorError(
                f"emulator not ready after {timeout} s; recent lines: {self._recent_text()}"
            )

    def stop(self):
        """Interrupt the program, release the mount and the port. Safe to call twice."""
        transport, self._transport = self._transport, None
        try:
            if transport is not None:
                try:
                    # Best effort: the port is closed whatever happens.
                    with contextlib.suppress(Exception):
                        transport.serial.write(b"\x03")
                        if self._mounted:
                            transport.umount_local()
                finally:
                    transport.close()
        finally:
            self._mounted = False
            if self._folder is not None:
                shutil.rmtree(self._folder, ignore_errors=True)
                self._folder = None

    # -- commands -----------------------------------------------------------------

    def command(self, line, timeout=1.0):
        """Send one command line and return the decoded JSON of its OK answer."""
        if self._transport is None:
            raise EmulatorError("not started")
        self._transport.serial.write((line + "\n").encode("utf-8"))
        answer = self._next_line(("OK ", "ERR "), timeout)
        if answer is None:
            raise EmulatorError(
                f"no answer to {line!r} within {timeout} s; recent lines: {self._recent_text()}"
            )
        if answer.startswith("ERR "):
            raise EmulatorError(answer[4:])
        return json.loads(answer[3:])

    def reset(self):
        self.command("reset")

    def plug(self, kind, device_id=None):
        suffix = f" {device_id}" if device_id else ""
        return self.command(f"plug {kind}{suffix}")["id"]

    def unplug(self, device_id):
        self.command(f"unplug {device_id}")

    def replug(self, device_id):
        self.command(f"replug {device_id}")

    def restart(self, device_id):
        self.command(f"restart {device_id}")

    def press(self, device_id):
        self.command(f"press {device_id}")

    def release(self, device_id):
        self.command(f"release {device_id}")

    def click(self, device_id, n=1):
        self.command(f"click {device_id} {n}")

    def turn(self, device_id, clicks):
        return self.command(f"turn {device_id} {clicks}")["position"]

    def level(self, device_id, percent):
        self.command(f"level {device_id} {percent}")

    def magnet(self, device_id, inside):
        self.command(f"magnet {device_id} {'in' if inside else 'out'}")

    def mute(self, device_id, what):
        self.command(f"mute {device_id} {what}")

    def state(self, device_id):
        return self.command(f"state {device_id}")

    def stats(self):
        return self.command("stats")

    def after(self, ms, line):
        self.command(f"after {ms} {line}")
