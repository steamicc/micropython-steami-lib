"""Mock tests of steami._boot (idle eyes displayed at boot on V1c and V1a/V1b)."""

import sys
from pathlib import Path

import pytest

from tests.fake_machine import FakePin, FakeSPI, steami_chips
from tests.fake_machine.i2c_bus import FakeI2CBus
from tests.runner.executor import load_driver_mock

ROOT = Path(__file__).parent.parent


@pytest.fixture
def boot_env():
    """Load steami._boot with fake machine, micropython and time modules."""
    load_driver_mock("gc9a01", None)
    for name in ("ssd1327", "steami"):
        path = str(ROOT / "lib" / name)
        if path not in sys.path:
            sys.path.insert(0, path)
    for mod in list(sys.modules):
        if mod == "steami" or mod.startswith(("steami.", "ssd1327", "gc9a01")):
            del sys.modules[mod]
    import steami._boot
    import steami.board

    steami.board.Steami.end()
    yield steami._boot, steami.board
    steami.board.Steami.end()


def _make_spi_pins():
    dc = FakePin("DATA_COMMAND_DISPLAY")
    cs = FakePin("CS_DISPLAY")
    rst = FakePin("RST_DISPLAY")
    spi = FakeSPI(1, dc=dc, cs=cs)
    return spi, dc, cs, rst


@pytest.mark.mock
def test_v1c_draws_yellow_eyes_before_dispon(boot_env, capsys):
    boot, board = boot_env
    i2c = steami_chips.board("V1c")
    spi, dc, cs, rst = _make_spi_pins()

    assert boot.show_idle_eyes(i2c=i2c, spi=spi, dc=dc, cs=cs, rst=rst) is True
    assert capsys.readouterr().out == ""
    assert board.Steami._detected is False
    assert board.Steami._display is None

    cmds = spi.commands()
    opcodes = [cmd for cmd, _ in cmds]
    ramwr_idx = opcodes.index(0x2C)
    dispon_idx = opcodes.index(0x29)
    assert ramwr_idx < dispon_idx

    frame = cmds[ramwr_idx][1]
    assert len(frame) == 240 * 240 * 2
    assert max(len(data) for _dc, _cs, data in spi.writes) <= 240 * 2 * 8

    def pixel(x, y):
        off = (y * 240 + x) * 2
        return (frame[off] << 8) | frame[off + 1]

    yellow = 0xFFE0
    black = 0x0000

    # Background is black
    assert pixel(0, 0) == black
    assert pixel(120, 120) == black
    assert pixel(61, 80) == black
    assert pixel(61, 119) == black

    # Both eye apices are yellow; inner hollows are black
    assert pixel(61, 88) == yellow
    assert pixel(179, 88) == yellow
    assert pixel(61, 110) == black
    assert pixel(179, 110) == black

    # Both eye legs near the horizontal bottom cut are yellow
    assert pixel(22, 115) == yellow
    assert pixel(100, 115) == yellow
    assert pixel(140, 115) == yellow
    assert pixel(218, 115) == yellow

    # Symmetric left and right eyes around x = 120
    for y in range(81, 119):
        for dx in range(1, 120):
            assert pixel(120 - dx, y) == pixel(120 + dx, y)


@pytest.mark.mock
def test_v1ab_draws_white_eyes_before_display_on(boot_env, capsys):
    boot, board = boot_env
    i2c = steami_chips.board("V1a/V1b")
    spi, dc, cs, rst = _make_spi_pins()

    assert boot.show_idle_eyes(i2c=i2c, spi=spi, dc=dc, cs=cs, rst=rst) is True
    assert capsys.readouterr().out == ""
    assert board.Steami._detected is False

    # Last SPI write must turn display on (SET_DISP | 0x01 = 0xAF) after data.
    assert spi.writes[-1] == (0, 0, b"\xaf")
    frame = b"".join(data for is_data, _cs, data in spi.writes if is_data)
    assert len(frame) == 128 * 128 // 2

    def pixel(x, y):
        byte = frame[y * 64 + (x >> 1)]
        return (byte & 0x0F) if (x & 1) else (byte >> 4)

    # Background and inner hollows are black
    assert pixel(0, 0) == 0
    assert pixel(64, 64) == 0
    assert pixel(32, 42) == 0
    assert pixel(32, 64) == 0
    assert pixel(32, 58) == 0
    assert pixel(95, 58) == 0

    # Both eye apices and legs are lit white (15)
    assert pixel(32, 47) == 15
    assert pixel(95, 47) == 15
    assert pixel(11, 61) == 15
    assert pixel(53, 61) == 15
    assert pixel(74, 61) == 15
    assert pixel(116, 61) == 15


@pytest.mark.mock
def test_unknown_board_skips_screen(boot_env, capsys):
    boot, _ = boot_env
    i2c = FakeI2CBus({})
    spi, dc, cs, rst = _make_spi_pins()

    assert boot.show_idle_eyes(i2c=i2c, spi=spi, dc=dc, cs=cs, rst=rst) is False
    assert spi.writes == []
    assert capsys.readouterr().out == ""


@pytest.mark.mock
def test_spi_error_never_blocks_boot(boot_env):
    boot, _ = boot_env
    i2c = steami_chips.board("V1c")
    spi, dc, cs, rst = _make_spi_pins()

    def failing_write(_buf):
        raise OSError("SPI failure")

    spi.write = failing_write
    assert boot.show_idle_eyes(i2c=i2c, spi=spi, dc=dc, cs=cs, rst=rst) is False
