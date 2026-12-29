"""PC client of the Jacdac module emulator (text commands over the USB serial port)."""

import contextlib
import json
import shutil
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

# Root of the project
PROJECT_ROOT = Path(__file__).parent.parent.parent

# Sources the board program needs, flat at the root of the mounted folder.
SOURCES = (
    PROJECT_ROOT / "lib" / "jacdac" / "jacdac.py",
    PROJECT_ROOT / "lib" / "jacdac" / "jacdac_byteport.py",
    PROJECT_ROOT / "lib" / "jacdac" / "jacdac_port_stm32wb.py",
    PROJECT_ROOT / "lib" / "jacdac" / "jacdac_native.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "jacdac_model.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "emulator_core.py",
    PROJECT_ROOT / "tests" / "jacdac_emulator" / "jacdac_emulator.py",
)

RUN_COMMAND = "import jacdac_emulator\njacdac_emulator.run()"
KEPT_PREFIXES = ("READY ", "OK ", "ERR ")
HELLO_TIMEOUT = 0.5
POLL_INTERVAL = 0.002
# The probe: the leading line end ends what a previous stop() left on the line ("\x03\x03"
# has no line end); the ERR it may get is ignored, as any line but the OK.
PROBE = b"\nhello\n"
DRAIN_TIMEOUT = 1.0  # seconds: a board that never stops writing must not hang start()
LATE_ANSWER_WAIT = 0.1  # seconds spent dropping a late answer after a timeout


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
        watchdog_margin: seconds added to the start timeout before the watchdog closes the
            port to unblock a hung mpremote call.
    """

    def __init__(self, port, transport_factory=None, watchdog_margin=5.0):
        self.port = port
        self._watchdog_margin = watchdog_margin
        self._raw_serial = None  # the pyserial port, kept before mount_local wraps it
        self._watchdog = None
        self._watchdog_fired = False
        self._factory = transport_factory or _default_transport
        self._transport = None
        self._folder = None
        self._mounted = False
        self._buffer = b""
        self._lines = deque()  # kept lines (READY / OK / ERR) not yet consumed
        self._recent = deque(maxlen=8)  # ignored lines, for error messages
        # The `hello` answer of a flashed (Arduino) emulator, {} until start() and for the
        # uploaded MicroPython emulator: a test skips what the emulator cannot do.
        self.capabilities = {}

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
        deadline = time.monotonic() + DRAIN_TIMEOUT
        while time.monotonic() < deadline and self._pump():
            pass
        self._buffer = b""
        self._lines.clear()

    def _purge(self, wait=0.0):
        """Drop the kept lines nobody waits for (late answers), after reading for `wait` s."""
        deadline = time.monotonic() + wait
        while True:
            while self._pump():
                pass
            if time.monotonic() >= deadline:
                break
            time.sleep(POLL_INTERVAL)
        self._recent.extend(self._lines)
        self._lines.clear()

    # -- lifecycle ----------------------------------------------------------------

    def start(self, timeout=20.0):
        """Open the port and make sure the emulator is running and ready."""
        if self._transport is not None:
            raise EmulatorError("already started")
        self._recent.clear()
        self._buffer = b""
        self._lines.clear()
        self.capabilities = {}
        self._transport = self._factory(self.port)
        self._raw_serial = self._transport.serial
        self._watchdog_fired = False
        try:
            self._transport.serial.write(PROBE)
            line = self._next_line("OK ", HELLO_TIMEOUT)
            if line is not None:
                try:
                    hello = json.loads(line[3:])
                    if hello.get("impl") == "arduino":
                        self.capabilities = hello
                        return
                except ValueError:
                    pass
            self._drain()
            self._watchdog = threading.Timer(timeout + self._watchdog_margin, self._on_watchdog)
            self._watchdog.daemon = True
            self._watchdog.start()
            self._upload_and_run(timeout)
        except BaseException as err:
            fired = self._watchdog_fired
            self.stop()
            if fired and not isinstance(err, EmulatorError):
                raise EmulatorError(
                    f"emulator start hung and the port was closed; "
                    f"recent lines: {self._recent_text()} ({err!r})"
                ) from err
            raise
        finally:
            if self._watchdog is not None:
                self._watchdog.cancel()
                self._watchdog = None

    def _on_watchdog(self):
        """Close the port so that a blocked mpremote read or write raises."""
        self._watchdog_fired = True
        with contextlib.suppress(Exception):
            self._raw_serial.close()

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
        """Interrupt the program and release the port and the temporary folder.

        Does not unmount: umount_local() runs through the mount's serial wrapper, which can
        wait forever on a wedged board. Ctrl-C is written twice to the underlying port, which
        is then closed; the next start() soft-resets the board, which drops the remote mount.
        Safe to call twice.
        """
        raw, self._raw_serial = self._raw_serial, None
        self._transport = None
        self.capabilities = {}
        self._mounted = False
        try:
            if raw is not None:
                with contextlib.suppress(Exception):
                    raw.write(b"\x03\x03")
                with contextlib.suppress(Exception):
                    raw.close()
        finally:
            if self._folder is not None:
                shutil.rmtree(self._folder, ignore_errors=True)
                self._folder = None

    # -- commands -----------------------------------------------------------------

    def command(self, line, timeout=1.0):
        """Send one command line and return the decoded JSON of its OK answer.

        A late answer to an earlier command (one that timed out) is dropped before the line is
        written, so it is never taken for this command's answer.
        """
        if self._transport is None:
            raise EmulatorError("not started")
        self._purge()
        self._transport.serial.write((line + "\n").encode("utf-8"))
        answer = self._next_line(("OK ", "ERR "), timeout)
        if answer is None:
            self._purge(LATE_ANSWER_WAIT)
            raise EmulatorError(
                f"no answer to {line!r} within {timeout} s; recent lines: {self._recent_text()}"
            )
        if answer.startswith("ERR "):
            raise EmulatorError(answer[4:])
        try:
            return json.loads(answer[3:])
        except ValueError as err:
            raise EmulatorError(f"malformed answer to {line!r}: {answer!r}") from err

    def reset(self):
        self.command("reset")

    def plug(self, kind, device_id=None):
        suffix = f" {device_id}" if device_id else ""
        return self.command(f"plug {kind}{suffix}")["id"]

    def unplug(self, device_id):
        self.command(f"unplug {device_id}")

    def replug(self, device_id, cold=False):
        """Plug a module in again; `cold`: it lost its supply meanwhile, and starts again."""
        self.command(f"replug {device_id}{' cold' if cold else ''}")

    def restart(self, device_id, late_ms=None):
        """Restart a module; `late_ms`: its first announce leaves that many ms later."""
        suffix = "" if late_ms is None else f" {late_ms}"
        self.command(f"restart {device_id}{suffix}")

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

    def climate(self, device_id, celsius, percent):
        self.command(f"climate {device_id} {celsius} {percent}")

    def distance(self, device_id, cm):
        self.command(f"distance {device_id} {cm}")

    def ph(self, device_id, value):
        self.command(f"ph {device_id} {value}")

    def line(self, device_id, first, second, third):
        """The light sent back to each spot of a Line Sensor, in percent."""
        self.command(f"line {device_id} {first} {second} {third}")

    def force(self, device_id, x, y, z):
        """Forces in g, in the axes of the library: (0, 0, -1) lies flat, components up."""
        self.command(f"force {device_id} {x} {y} {z}")

    def gesture(self, device_id, name):
        """Send a gesture; False when the module sleeps, and tells nothing."""
        return self.command(f"gesture {device_id} {name}")["told"]

    def power(self, device_id, status):
        self.command(f"power {device_id} {status}")

    def mute(self, device_id, what):
        self.command(f"mute {device_id} {what}")

    def state(self, device_id):
        return self.command(f"state {device_id}")

    def stats(self):
        return self.command("stats")

    def after(self, ms, line):
        self.command(f"after {ms} {line}")

    def physical(self, *args):
        """Control the physical-layer check (Arduino emulator only), or read its counters.

        `physical("on")`, `physical("off")`, `physical("rx_ready", us)` and
        `physical("panic_window", us)` answer `{}`; `physical()` answers the counters and
        clears them.
        """
        return self.command(" ".join(("physical", *map(str, args))))
