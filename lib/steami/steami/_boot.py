"""Idle boot screen for the STeaMi board (two yellow/white eye arcs).

Called at firmware startup and soft reset by the frozen ``_boot.py`` in
``steamicc/micropython-steami`` so programs that do not use the screen still
display the iconic STeaMi eyes instead of uninitialised or stale panel RAM.

Design constraints:
- Silent: never prints on the serial console and never touches ``Steami`` state.
- Fast: detects V1c vs V1a/V1b by I2C probe only (no slow DAPLink config read).
- Zero residual RAM: streams row by row over SPI without allocating a full
  framebuffer, then runs ``gc.collect()``.
- Fault-tolerant: any I2C/SPI error returns ``False`` without blocking boot.
"""

import gc
from time import sleep_ms, sleep_us

from micropython import const

from steami.const import ADDRESS, PROBES, Release

# GC9A01 (V1c, 240x240 RGB565) idle eyes geometry, matching the board visuals.
_V1C_CX_LEFT = const(61)
_V1C_CX_RIGHT = const(179)
_V1C_CY = const(127)
_V1C_R_OUT = const(46)
_V1C_R_IN = const(32)
_V1C_Y_TOP = const(81)
_V1C_Y_BOT = const(118)
_V1C_YELLOW_HI = const(0xFF)  # RGB565 0xFFE0 (#FFFF00), high byte first
_V1C_YELLOW_LO = const(0xE0)
_V1C_BLANK_ROWS = const(8)

# SSD1327 (V1a/V1b, 128x128 GS4_HMSB) scaled proportionally (128 / 240).
_V1AB_WIDTH = const(128)
_V1AB_HEIGHT = const(128)
_V1AB_CX_LEFT = const(32)
_V1AB_CX_RIGHT = const(95)
_V1AB_CY = const(68)
_V1AB_R_OUT = const(25)
_V1AB_R_IN = const(17)
_V1AB_Y_TOP = const(43)
_V1AB_Y_BOT = const(63)
_V1AB_SPI_RATE = const(10_000_000)

# The commands and delays of the two screens, the same as in gc9a01/device.py and
# ssd1327/device.py: written again here because a private constant, which takes no
# room in the flash, cannot be imported. tests/test_screen_constants_mock.py
# compares them.
# GC9A01
_SLPOUT = const(0x11)
_DISPON = const(0x29)
_CASET = const(0x2A)
_RASET = const(0x2B)
_RAMWR = const(0x2C)
_RESET_PULSE_MS = const(10)
_RESET_DELAY_MS = const(120)
_SLEEP_DELAY_MS = const(120)
_DISPON_DELAY_MS = const(20)

# SSD1327
_SET_COL_ADDR = const(0x15)
_SET_SCROLL_DEACTIVATE = const(0x2E)
_SET_ROW_ADDR = const(0x75)
_SET_CONTRAST = const(0x81)
_SET_SEG_REMAP = const(0xA0)
_SET_DISP_START_LINE = const(0xA1)
_SET_DISP_OFFSET = const(0xA2)
_SET_DISP_MODE = const(0xA4)  # 0xA4 normal, 0xA5 all on, 0xA6 all off, 0xA7 when inverted
_SET_MUX_RATIO = const(0xA8)
_SET_FN_SELECT_A = const(0xAB)
_SET_DISP = const(0xAE)  # 0xAE power off, 0xAF power on
_SET_PHASE_LEN = const(0xB1)
_SET_DISP_CLK_DIV = const(0xB3)
_SET_SECOND_PRECHARGE = const(0xB6)
_SET_GRAYSCALE_LINEAR = const(0xB9)
_SET_PRECHARGE = const(0xBC)
_SET_VCOM_DESEL = const(0xBE)
_SET_FN_SELECT_B = const(0xD5)
_SET_COMMAND_LOCK = const(0xFD)


def _isqrt(n):
    """Return floor(sqrt(n)) for non-negative int n using integer Newton steps."""
    if n <= 0:
        return 0
    x = n
    y = (x + 1) >> 1
    while y < x:
        x = y
        y = (x + n // x) >> 1
    return x


def _eye_spans(y, cy, r_out, r_in, cx_left, cx_right):
    """Return inclusive (x0, x1) horizontal spans for both eye arcs on row y."""
    dy = cy - y
    dy2 = dy * dy
    r_out2 = r_out * r_out
    if dy2 > r_out2:
        return ()
    dx_out = _isqrt(r_out2 - dy2)
    r_in2 = r_in * r_in
    if dy2 >= r_in2:
        return (
            (cx_left - dx_out, cx_left + dx_out),
            (cx_right - dx_out, cx_right + dx_out),
        )
    dx_in = _isqrt(r_in2 - dy2)
    return (
        (cx_left - dx_out, cx_left - dx_in - 1),
        (cx_left + dx_in + 1, cx_left + dx_out),
        (cx_right - dx_out, cx_right - dx_in - 1),
        (cx_right + dx_in + 1, cx_right + dx_out),
    )


def _detect_release(i2c):
    """Detect V1c vs V1a/V1b by I2C chip-ID probe without touching Steami state."""
    for chip, reg, ids, release in PROBES:
        try:
            data = i2c.readfrom_mem(ADDRESS[chip], reg, 1)
        except OSError:
            continue
        if len(data) == 1 and data[0] in ids:
            return release
    return Release.UNKNOWN


def _fill_gc9a01_row(row, y, width):
    """Fill yellow RGB565 eye pixels into a zeroed GC9A01 row buffer."""
    for x0, x1 in _eye_spans(y, _V1C_CY, _V1C_R_OUT, _V1C_R_IN, _V1C_CX_LEFT, _V1C_CX_RIGHT):
        start = 0 if x0 < 0 else x0
        end = width - 1 if x1 >= width else x1
        idx = start * 2
        limit = end * 2
        while idx <= limit:
            row[idx] = _V1C_YELLOW_HI
            row[idx + 1] = _V1C_YELLOW_LO
            idx += 2


def _draw_gc9a01(spi, dc, cs, rst):
    """Initialise the V1c GC9A01 panel and stream the black + yellow eyes screen."""
    from gc9a01.const import BAUDRATE, HEIGHT, INIT_SEQUENCE, WIDTH

    cmd_buf = bytearray(1)

    def write(cmd, data=None):
        dc.value(0)
        cmd_buf[0] = cmd
        spi.write(cmd_buf)
        if data:
            dc.value(1)
            spi.write(data)

    def command(cmd, data=None):
        cs.value(0)
        write(cmd, data)
        cs.value(1)

    cs.init(cs.OUT, value=1)
    dc.init(dc.OUT, value=0)
    spi.init(baudrate=BAUDRATE, polarity=0, phase=0)
    rst.init(rst.OUT, value=1)
    sleep_ms(_RESET_PULSE_MS)
    rst.value(0)
    sleep_ms(_RESET_PULSE_MS)
    rst.value(1)
    sleep_ms(_RESET_DELAY_MS)

    seq = memoryview(INIT_SEQUENCE)
    i = 0
    while i < len(seq):
        n = seq[i + 1]
        command(seq[i], seq[i + 2 : i + 2 + n])
        i += 2 + n
    command(_SLPOUT)
    sleep_ms(_SLEEP_DELAY_MS)

    window = bytearray(4)
    row_bytes = WIDTH * 2
    blank = bytearray(row_bytes * _V1C_BLANK_ROWS)
    blank_mv = memoryview(blank)
    row = bytearray(row_bytes)

    def write_blank_rows(count):
        rem = count
        while rem > 0:
            chunk = _V1C_BLANK_ROWS if rem >= _V1C_BLANK_ROWS else rem
            spi.write(blank if chunk == _V1C_BLANK_ROWS else blank_mv[: chunk * row_bytes])
            rem -= chunk

    cs.value(0)
    window[2] = (WIDTH - 1) >> 8
    window[3] = (WIDTH - 1) & 0xFF
    write(_CASET, window)
    window[2] = (HEIGHT - 1) >> 8
    window[3] = (HEIGHT - 1) & 0xFF
    write(_RASET, window)
    write(_RAMWR)
    dc.value(1)

    write_blank_rows(_V1C_Y_TOP)
    for y in range(_V1C_Y_TOP, _V1C_Y_BOT + 1):
        row[:] = blank_mv[:row_bytes]
        _fill_gc9a01_row(row, y, WIDTH)
        spi.write(row)
    write_blank_rows(HEIGHT - _V1C_Y_BOT - 1)
    cs.value(1)

    command(_DISPON)
    sleep_ms(_DISPON_DELAY_MS)


def _draw_ssd1327(spi, dc, cs, rst):
    """Initialise the V1a/V1b SSD1327 OLED and stream the black + white eyes screen."""
    cmd_buf = bytearray(1)

    def write_cmd(cmd):
        cs.value(1)
        dc.value(0)
        cs.value(0)
        cmd_buf[0] = cmd
        spi.write(cmd_buf)
        cs.value(1)

    def write_data(buf):
        cs.value(1)
        dc.value(1)
        cs.value(0)
        spi.write(buf)
        cs.value(1)

    dc.init(dc.OUT, value=0)
    rst.init(rst.OUT, value=1)
    cs.init(cs.OUT, value=1)
    rst.value(0)
    sleep_us(500)
    rst.value(1)

    spi.init(baudrate=_V1AB_SPI_RATE, polarity=0, phase=0)
    for cmd in (
        _SET_COMMAND_LOCK,
        0x12,
        _SET_DISP,
        _SET_DISP_START_LINE,
        0x00,
        _SET_DISP_OFFSET,
        0x00,
        _SET_SEG_REMAP,
        0x51,
        _SET_MUX_RATIO,
        _V1AB_HEIGHT - 1,
        _SET_FN_SELECT_A,
        0x01,
        _SET_PHASE_LEN,
        0x51,
        _SET_DISP_CLK_DIV,
        0x01,
        _SET_PRECHARGE,
        0x08,
        _SET_VCOM_DESEL,
        0x07,
        _SET_SECOND_PRECHARGE,
        0x01,
        _SET_FN_SELECT_B,
        0x62,
        _SET_GRAYSCALE_LINEAR,
        _SET_CONTRAST,
        0x7F,
        _SET_DISP_MODE,
        _SET_COL_ADDR,
        0,
        (_V1AB_WIDTH // 2) - 1,
        _SET_ROW_ADDR,
        0,
        _V1AB_HEIGHT - 1,
        _SET_SCROLL_DEACTIVATE,
    ):
        write_cmd(cmd)

    row_bytes = _V1AB_WIDTH // 2
    blank = bytearray(row_bytes)
    row = bytearray(row_bytes)
    for y in range(_V1AB_HEIGHT):
        if _V1AB_Y_TOP <= y <= _V1AB_Y_BOT:
            row[:] = blank
            for x0, x1 in _eye_spans(
                y, _V1AB_CY, _V1AB_R_OUT, _V1AB_R_IN, _V1AB_CX_LEFT, _V1AB_CX_RIGHT
            ):
                start = 0 if x0 < 0 else x0
                end = _V1AB_WIDTH - 1 if x1 >= _V1AB_WIDTH else x1
                for x in range(start, end + 1):
                    row[x >> 1] |= 0x0F if (x & 1) else 0xF0
            write_data(row)
        else:
            write_data(blank)

    write_cmd(_SET_DISP | 0x01)


def show_idle_eyes(
    i2c: "I2C | None" = None,
    spi: "SPI | None" = None,
    dc: "Pin | None" = None,
    cs: "Pin | None" = None,
    rst: "Pin | None" = None,
) -> bool:
    """Display the STeaMi idle eyes on the board screen; return True on success."""
    try:
        if i2c is None:
            from machine import I2C

            i2c = I2C("I2CINT")
        release = _detect_release(i2c)
        if release == Release.UNKNOWN:
            return False
        if spi is None or dc is None or cs is None or rst is None:
            from machine import SPI, Pin

            spi = SPI(1) if spi is None else spi
            dc = Pin("DATA_COMMAND_DISPLAY") if dc is None else dc
            cs = Pin("CS_DISPLAY") if cs is None else cs
            rst = Pin("RST_DISPLAY") if rst is None else rst
        if release == Release.V1C:
            _draw_gc9a01(spi, dc, cs, rst)
        else:
            _draw_ssd1327(spi, dc, cs, rst)
        return True
    except Exception:
        return False
    finally:
        gc.collect()
