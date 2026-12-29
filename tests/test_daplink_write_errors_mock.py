"""Write errors of the DAPLink bridge, with its real timing (issues #963, #967).

The DAPLink chip runs its commands from a 30 ms tick and answers the reads from
the same tick, before the step of the command. It reports a failed write only
through bit 7 of ERROR, and clears this bit at the next command, STATUS
included: ERROR has to be read first.
"""

import sys

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

ADDR = 0x3B
TICK_MS = 30

SET_FILENAME, GET_FILENAME, WRITE_DATA = 0x03, 0x04, 0x11
WRITE_CONFIG, CLEAR_CONFIG = 0x30, 0x32
STATUS, ERROR = 0x80, 0x81

BAD_FILENAME, FILE_FULL, FAILED = 0x02, 0x04, 0x80


class FakeFirmware:
    """The I2C side of source/board/steami/steami32.c (steamicc/DAPLink).

    fail: the opcodes that fail in the flash. failures counts down: only the
    first ones fail. late_ms delays every tick that runs a step, full is a
    file with no room left, and second_page a write that crosses a page.
    """

    def __init__(self):
        self.now = 7  # any phase between two ticks
        self.next_tick = TICK_MS
        self.steps = []
        self.answer = None
        self.error = 0
        self.fail = set()
        self.failures = 1000
        self.late_ms = 0
        self.full = False
        self.second_page = False
        self.config = bytearray(b"\xff" * 1024)
        self.file = b""
        self.name = b"\xff" * 11

    # The clock of the driver.

    def sleep_ms(self, ms):
        end = self.now + ms
        while self.next_tick <= end:
            self._tick()
        self.now = end

    def _tick(self):
        self.now = max(self.now, self.next_tick)
        self.next_tick += TICK_MS
        if self.steps:
            self.next_tick += self.late_ms
            self.steps.pop(0)()

    # The bus.

    def writeto(self, addr, frame):
        assert addr == ADDR
        self._receive(frame[0], bytes(frame[1:]))

    def writeto_mem(self, addr, reg, data):
        self.writeto(addr, bytes([reg]) + bytes(data))

    def readfrom_mem_into(self, addr, reg, buf):
        buf[:] = self.readfrom_mem(addr, reg, len(buf))

    def readfrom_mem(self, addr, reg, n):
        self.writeto(addr, bytes([reg]))
        while self.answer is None:
            self._tick()
        # Answered at the next tick, before the step of the command.
        answer = self.answer
        self._tick()
        return answer[:n]

    def _receive(self, cmd, args):
        self.answer = None
        if cmd == ERROR:
            self.answer = bytes([self.error])
            self.error = 0
            return
        if cmd == STATUS:
            self.answer = b"\x81" if self.steps else b"\x01"
        elif not self.steps:
            if cmd == GET_FILENAME:
                self.steps = [self._load_name]
            else:
                self.steps = {
                    WRITE_DATA: [self._count, lambda: self._append(args), self._idle],
                    WRITE_CONFIG: [lambda: self._write_config(args)],
                    CLEAR_CONFIG: [lambda: self._run(CLEAR_CONFIG)],
                    SET_FILENAME: [lambda: self._check_name(args), lambda: self._store(args)],
                }[cmd]
        self.error &= ~FAILED

    # The steps of the commands.

    def _idle(self):
        pass

    def _run(self, cmd):
        """False, with the error bit, when the command fails: it then ends at once."""
        if cmd in self.fail and self.failures > 0:
            self.failures -= 1
            self.error |= FAILED
            self.steps = []
            return False
        return True

    def _count(self):
        if self.full:
            self.error |= FILE_FULL
            self.steps = []
        elif self.second_page:
            self.steps.insert(0, self._idle)

    def _append(self, args):
        if self._run(WRITE_DATA):
            self.file += args[1 : 1 + args[0]]

    def _write_config(self, args):
        if self._run(WRITE_CONFIG):
            offset = args[0] << 8 | args[1]
            self.config[offset : offset + args[2]] = args[3 : 3 + args[2]]

    def _check_name(self, name):
        if any(c in b'"*+,./:;<=>?[\\]|' for c in name):
            self.error |= BAD_FILENAME
            self.steps = []

    def _store(self, name):
        if self._run(SET_FILENAME):
            self.name = name

    def _load_name(self):
        self.answer = self.name


@pytest.fixture
def chip(monkeypatch):
    """(firmware, bridge, flash), on the clock of the firmware."""
    firmware = FakeFirmware()
    bridge_module, _ = load_driver_mock("daplink_bridge", firmware)
    monkeypatch.setattr(bridge_module, "sleep_ms", firmware.sleep_ms)
    monkeypatch.setattr(bridge_module, "ticks_ms", lambda: firmware.now)
    flash_module, _ = load_driver_mock("daplink_flash", firmware)
    bridge = bridge_module.DaplinkBridge(firmware)
    yield firmware, bridge, flash_module.DaplinkFlash(bridge)
    cleanup_driver("daplink_flash")
    cleanup_driver("daplink_bridge")
    sys.modules.pop("daplink_bridge.const", None)


PHASES = range(TICK_MS)


@pytest.mark.parametrize("phase", PHASES)
def test_a_failed_write_raises(chip, phase):
    firmware, _, flash = chip
    firmware.now = phase
    firmware.fail = {WRITE_DATA}
    with pytest.raises(OSError, match="0x80"):
        flash.write_line("21.5;1013")
    assert firmware.file == b""


def test_a_failed_first_block_stops_the_write(chip):
    # Only the first of the three blocks fails: the others are not written after it.
    firmware, _, flash = chip
    firmware.fail = {WRITE_DATA}
    firmware.failures = 1
    with pytest.raises(OSError, match="0x80"):
        flash.write("x" * 80)
    assert firmware.file == b""


@pytest.mark.parametrize("phase", PHASES)
def test_a_good_write(chip, phase):
    firmware, _, flash = chip
    firmware.now = phase
    text = "0123456789" * 8
    written = flash.write(text)
    assert written == 80
    assert firmware.file == text.encode()


def test_a_write_is_not_slower_than_documented(chip):
    firmware, _, flash = chip
    start = firmware.now
    flash.write("x" * 300)
    assert (firmware.now - start) / 300 < 7


@pytest.mark.parametrize("late_ms", [25, 90, 200])
def test_a_late_chip_loses_no_error(chip, late_ms):
    firmware, _, flash = chip
    firmware.late_ms = late_ms
    assert flash.write_line("ok") == 3
    assert firmware.file == b"ok\n"
    firmware.fail = {WRITE_DATA}
    with pytest.raises(OSError, match="0x80"):
        flash.write_line("lost")


def test_a_full_file_raises(chip):
    firmware, _, flash = chip
    firmware.full = True
    with pytest.raises(OSError, match="0x04"):
        flash.write_line("x")


def test_an_old_error_does_not_fail_a_good_write(chip):
    firmware, _, flash = chip
    firmware.error = BAD_FILENAME
    assert flash.write_line("ok") == 3
    assert firmware.file == b"ok\n"


def test_an_answer_that_comes_too_late_is_not_an_error(chip, monkeypatch):
    # After 500 ms, the DAPLink chip sends 0xFF instead of the answer.
    firmware, bridge, flash = chip
    answers = [0x00, 0xFF]
    real = bridge._error
    monkeypatch.setattr(bridge, "_error", lambda: answers.pop(0) if answers else real())
    assert flash.write_line("ok") == 3
    assert answers == []
    assert firmware.file == b"ok\n"


def test_a_failure_on_the_second_page_raises(chip):
    # The data crosses a page: the chip writes the rest in one more step.
    firmware, _, flash = chip
    firmware.second_page = True
    assert flash.write_line("ok") == 3
    firmware.fail = {WRITE_DATA}
    with pytest.raises(OSError, match="0x80"):
        flash.write_line("lost")


@pytest.mark.parametrize("phase", PHASES)
def test_a_failed_config_erase_raises(chip, phase):
    firmware, bridge, _ = chip
    firmware.now = phase
    firmware.fail = {CLEAR_CONFIG}
    with pytest.raises(OSError, match="clear error: 0x80"):
        bridge.clear_config()


@pytest.mark.parametrize("phase", PHASES)
def test_a_failed_config_write_raises(chip, phase):
    # The first of the three blocks fails, the next ones would be written.
    firmware, bridge, _ = chip
    firmware.now = phase
    firmware.fail = {WRITE_CONFIG}
    firmware.failures = 1
    with pytest.raises(OSError, match="write error: 0x80"):
        bridge.write_config("x" * 60)


def test_an_old_error_does_not_fail_a_good_config_write(chip):
    firmware, bridge, _ = chip
    firmware.error = BAD_FILENAME
    bridge.clear_config()
    firmware.error = BAD_FILENAME
    bridge.write_config("x" * 60)
    assert firmware.config[:61] == b"x" * 60 + b"\xff"


def test_set_filename(chip):
    firmware, _, flash = chip
    firmware.error = FILE_FULL
    flash.set_filename("data", "csv")
    assert firmware.name == b"DATA    CSV"
    assert flash.get_filename() == ("DATA", "CSV")


def test_a_refused_filename_raises_and_does_not_fail_the_next_write(chip):
    firmware, _, flash = chip
    with pytest.raises(OSError, match="0x02"):
        flash.set_filename("A/B", "CSV")
    assert flash.write_line("ok") == 3
    assert firmware.file == b"ok\n"


def test_a_filename_that_is_not_stored_raises(chip):
    # The STATUS polls clear the error: the driver reads the name back.
    firmware, _, flash = chip
    firmware.fail = {SET_FILENAME}
    with pytest.raises(OSError, match="not stored"):
        flash.set_filename("DATA", "CSV")
