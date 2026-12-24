"""Mock tests of the DAPLink firmware version read over I2C (issue #242).

A firmware that knows GET_VERSION (0x02) sets bit 0 of STATUS (0x80) and
answers 0x02 with 12 bytes: b"STM1", the release number N of the
YYYY-MM-DD.N release name, then the date YYYYMMDD (uint32 little-endian).
Older firmwares ignore 0x02 and stretch SCL for 500 ms on the next read, so
DaplinkBridge never sends 0x02 unless STATUS was read cleanly, idle, with
bit 0 set.
"""

import struct
import sys

import pytest

from tests.fake_machine import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

ADDR = 0x3B
CMD_GET_VERSION = 0x02
REG_STATUS = 0x80


def payload(release, date, mark=b"STM1"):
    return mark + struct.pack("<II", release, date)


class LoggingI2C(FakeI2C):
    """FakeI2C that logs every register read, and can fail on demand."""

    def __init__(self, **kwargs):
        super().__init__(address=ADDR, **kwargs)
        self.reads = []
        self.fail = False

    def readfrom_mem_into(self, addr, reg, buf, *, addrsize=8):
        self.reads.append(reg)
        if self.fail:
            raise OSError(19)  # ENODEV: nothing answers
        super().readfrom_mem_into(addr, reg, buf, addrsize=addrsize)

    def readfrom_mem(self, addr, reg, nbytes, *, addrsize=8):
        self.reads.append(reg)
        if self.fail:
            raise OSError(19)
        return super().readfrom_mem(addr, reg, nbytes, addrsize=addrsize)

    def set(self, reg, value):
        self._registers[reg] = bytes([value]) if isinstance(value, int) else bytes(value)

    def sent_get_version(self):
        """True if 0x02 went on the bus, as a register read or a write."""
        written = any(
            reg == CMD_GET_VERSION or (reg is None and data[:1] == b"\x02")
            for reg, data in self.get_write_log()
        )
        return written or CMD_GET_VERSION in self.reads


@pytest.fixture
def bridge_of(monkeypatch):
    """Build a DaplinkBridge on a LoggingI2C with the given STATUS and 0x02 answer."""
    loaded = []

    def build(status, answer=None):
        i2c = LoggingI2C(registers={REG_STATUS: status, 0x81: 0x00})
        if answer is not None:
            i2c.set(CMD_GET_VERSION, answer)
        module, _ = load_driver_mock("daplink_bridge", i2c)
        loaded.append(True)
        monkeypatch.setattr(module, "sleep_ms", lambda ms: None)
        return module.DaplinkBridge(i2c), i2c

    yield build
    if loaded:
        cleanup_driver("daplink_bridge")


# --------------------------------------------------
# Firmware with GET_VERSION
# --------------------------------------------------


def test_new_firmware_gives_release_and_date(bridge_of):
    dev, i2c = bridge_of(0x01, payload(3, 20261125))
    assert dev.firmware_version() == (3, 20261125)
    assert i2c.sent_get_version()


def test_new_firmware_release_name(bridge_of):
    dev, _ = bridge_of(0x01, payload(3, 20261125))
    assert dev.firmware_release_name() == "2026-11-25.3"


def test_release_name_pads_month_and_day(bridge_of):
    dev, _ = bridge_of(0x01, payload(12, 20270105))
    assert dev.firmware_release_name() == "2027-01-05.12"


def test_local_build_is_dev(bridge_of):
    dev, _ = bridge_of(0x01, payload(0, 0))
    assert dev.firmware_version() == (0, 0)
    assert dev.firmware_release_name() == "dev"


def test_version_is_cached(bridge_of):
    dev, i2c = bridge_of(0x01, payload(3, 20261125))
    dev.firmware_version()
    i2c.reads.clear()
    assert dev.firmware_version() == (3, 20261125)
    assert dev.firmware_release_name() == "2026-11-25.3"
    assert i2c.reads == []


def test_busy_bit_ignored_once_idle(bridge_of):
    # STATUS reads BUSY first, then idle with bit 0: the bridge waits, then asks.
    dev, i2c = bridge_of(0x01, payload(3, 20261125))
    i2c.set_register_sequence(REG_STATUS, [b"\x81"])
    assert dev.firmware_version() == (3, 20261125)


# --------------------------------------------------
# Firmwares without GET_VERSION, and bridges that do not answer
# --------------------------------------------------


def test_old_firmware_gives_none_and_never_sends_0x02(bridge_of):
    dev, i2c = bridge_of(0x00)
    assert dev.firmware_version() is None
    assert dev.firmware_release_name() is None
    assert not i2c.sent_get_version()


def test_old_firmware_result_is_cached(bridge_of):
    dev, i2c = bridge_of(0x00)
    dev.firmware_version()
    i2c.reads.clear()
    assert dev.firmware_version() is None
    assert i2c.reads == []


def test_mute_bridge_gives_none_never_sends_0x02_and_is_not_cached(bridge_of):
    # A mute bridge reads 0xFF: bit 0 is set, but so is BUSY.
    dev, i2c = bridge_of(0xFF, payload(3, 20261125))
    assert dev.firmware_version() is None
    assert not i2c.sent_get_version()
    i2c.set(REG_STATUS, 0x01)
    assert dev.firmware_version() == (3, 20261125)


def test_busy_bridge_gives_none_and_is_not_cached(bridge_of):
    dev, i2c = bridge_of(0x81, payload(3, 20261125))
    assert dev.firmware_version() is None
    assert not i2c.sent_get_version()
    i2c.set(REG_STATUS, 0x01)
    assert dev.firmware_version() == (3, 20261125)


def test_bus_error_gives_none_and_is_not_cached(bridge_of):
    dev, i2c = bridge_of(0x01, payload(3, 20261125))
    i2c.fail = True
    assert dev.firmware_version() is None
    assert dev.firmware_release_name() is None
    i2c.fail = False
    assert dev.firmware_version() == (3, 20261125)


@pytest.mark.parametrize(
    "answer",
    [payload(3, 20261125, mark=b"STM2"), b"\xff" * 12, b"STM1\x03"],
    ids=["other-mark", "all-0xff", "short"],
)
def test_bad_answer_gives_none_and_is_not_cached(bridge_of, answer):
    dev, i2c = bridge_of(0x01, answer)
    assert dev.firmware_version() is None
    assert dev.firmware_release_name() is None
    i2c.set(CMD_GET_VERSION, payload(3, 20261125))
    assert dev.firmware_version() == (3, 20261125)


# --------------------------------------------------
# Config zone shortcut
# --------------------------------------------------


def test_version_bit_means_config_zone_without_probe(bridge_of):
    dev, i2c = bridge_of(0x01)
    assert dev.has_config_zone() is True
    assert all(reg != 0x20 for reg, _ in i2c.get_write_log())


def test_no_version_bit_keeps_the_probe(bridge_of):
    dev, i2c = bridge_of(0x00)
    assert dev.has_config_zone() is True
    assert (0x20, b"\x00\x00") in i2c.get_write_log()


# --------------------------------------------------
# Busy timeout
# --------------------------------------------------


def test_wait_busy_counts_the_time_spent_in_the_reads(bridge_of, monkeypatch):
    # The DAPLink chip may hold a status read 500 ms or more before it answers
    # 0xFF: counting the 5 ms pauses alone, 500 ms would last 100 such reads.
    dev, i2c = bridge_of(0xFF)
    module = sys.modules["daplink_bridge.device"]
    clock = [0]

    def advance(ms):
        clock[0] += ms

    read = i2c.readfrom_mem_into

    def slow_read(*args, **kwargs):
        advance(600)
        read(*args, **kwargs)

    monkeypatch.setattr(i2c, "readfrom_mem_into", slow_read)
    monkeypatch.setattr(module, "sleep_ms", advance)
    monkeypatch.setattr(module, "ticks_ms", lambda: clock[0], raising=False)
    monkeypatch.setattr(module, "ticks_diff", lambda a, b: a - b, raising=False)
    with pytest.raises(OSError, match="busy timeout"):
        dev._wait_busy(2000)
    assert 2000 <= clock[0] < 2000 + 605
