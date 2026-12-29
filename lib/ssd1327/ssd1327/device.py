from time import sleep_us

import framebuf
from micropython import const

from ssd1327.const import SET_DISP_OFFSET, SET_SEG_REMAP

# commands
_SET_COL_ADDR = const(0x15)
_SET_SCROLL_DEACTIVATE = const(0x2E)
_SET_ROW_ADDR = const(0x75)
_SET_CONTRAST = const(0x81)
_SET_DISP_START_LINE = const(0xA1)
_SET_DISP_MODE = const(0xA4)  # 0xA4 normal, 0xA5 all on, 0xA6 all off, 0xA7 when inverted
_SET_MUX_RATIO = const(0xA8)
_SET_FN_SELECT_A = const(0xAB)
_SET_DISP = const(0xAE)  # 0xAE power off, 0xAF power on
_SET_PHASE_LEN = const(0xB1)
_SET_DISP_CLK_DIV = const(0xB3)
_SET_SECOND_PRECHARGE = const(0xB6)
_SET_GRAYSCALE_TABLE = const(0xB8)
_SET_GRAYSCALE_LINEAR = const(0xB9)
_SET_PRECHARGE = const(0xBC)
_SET_VCOM_DESEL = const(0xBE)
_SET_FN_SELECT_B = const(0xD5)
_SET_COMMAND_LOCK = const(0xFD)

# registers
_REG_CMD = const(0x80)
_REG_DATA = const(0x40)


class SSD1327(object):
    def __init__(self, width: int = 128, height: int = 128) -> None:
        self.width = width
        self.height = height
        self.buffer = bytearray(self.width * self.height // 2)
        self.framebuf = framebuf.FrameBuffer(
            self.buffer, self.width, self.height, framebuf.GS4_HMSB
        )

        self.col_addr = ((128 - self.width) // 4, 63 - ((128 - self.width) // 4))
        # 96x96     (8, 55)
        # 128x128   (0, 63)

        self.row_addr = (0, self.height - 1)
        # 96x96     (0, 95)
        # 128x128   (0, 127)

        self.offset = 128 - self.height
        # 96x96     32
        # 128x128   0

        self.power_on()
        self.init_display()

    def init_display(self) -> None:
        for cmd in (
            _SET_COMMAND_LOCK,
            0x12,  # Unlock
            _SET_DISP,  # Display off
            # Resolution and layout
            _SET_DISP_START_LINE,
            0x00,
            SET_DISP_OFFSET,
            self.offset,  # Set vertical offset by COM from 0~127
            # Set re-map
            # Enable column address re-map
            # Disable nibble re-map
            # Horizontal address increment
            # Enable COM re-map
            # Enable COM split odd even
            SET_SEG_REMAP,
            0x51,
            _SET_MUX_RATIO,
            self.height - 1,
            # Timing and driving scheme
            _SET_FN_SELECT_A,
            0x01,  # Enable internal VDD regulator
            _SET_PHASE_LEN,
            0x51,  # Phase 1: 1 DCLK, Phase 2: 5 DCLKs
            _SET_DISP_CLK_DIV,
            0x01,  # Divide ratio: 1, Oscillator Frequency: 0
            _SET_PRECHARGE,
            0x08,  # Set pre-charge voltage level: VCOMH
            _SET_VCOM_DESEL,
            0x07,  # Set VCOMH COM deselect voltage level: 0.86*Vcc
            _SET_SECOND_PRECHARGE,
            0x01,  # Second Pre-charge period: 1 DCLK
            _SET_FN_SELECT_B,
            0x62,  # Enable enternal VSL, Enable second precharge
            # Display
            _SET_GRAYSCALE_LINEAR,  # Use linear greyscale lookup table
            _SET_CONTRAST,
            0x7F,  # Medium brightness
            _SET_DISP_MODE,  # Normal, not inverted
            _SET_COL_ADDR,
            self.col_addr[0],
            self.col_addr[1],
            _SET_ROW_ADDR,
            self.row_addr[0],
            self.row_addr[1],
            _SET_SCROLL_DEACTIVATE,
            _SET_DISP | 0x01,
        ):  # Display on
            self.write_cmd(cmd)
        self.fill(0)
        self.write_data(self.buffer)

    def power_off(self) -> None:
        self.write_cmd(_SET_FN_SELECT_A)
        self.write_cmd(0x00)  # Disable internal VDD regulator, to save power
        self.write_cmd(_SET_DISP)

    def power_on(self) -> None:
        self.write_cmd(_SET_FN_SELECT_A)
        self.write_cmd(0x01)  # Enable internal VDD regulator
        self.write_cmd(_SET_DISP | 0x01)

    def contrast(self, contrast: int) -> None:
        self.write_cmd(_SET_CONTRAST)
        self.write_cmd(contrast)  # 0-255

    def rotate(self, rotate: bool) -> None:
        self.power_off()
        self.write_cmd(SET_DISP_OFFSET)
        self.write_cmd(self.height if rotate else self.offset)
        self.write_cmd(SET_SEG_REMAP)
        self.write_cmd(0x42 if rotate else 0x51)
        self.power_on()

    def invert(self, invert: bool) -> None:
        self.write_cmd(
            _SET_DISP_MODE | (invert & 1) << 1 | (invert & 1)
        )  # 0xA4=Normal, 0xA7=Inverted

    def show(self) -> None:
        self.write_cmd(_SET_COL_ADDR)
        self.write_cmd(self.col_addr[0])
        self.write_cmd(self.col_addr[1])
        self.write_cmd(_SET_ROW_ADDR)
        self.write_cmd(self.row_addr[0])
        self.write_cmd(self.row_addr[1])
        self.write_data(self.buffer)

    def show_rows(self, y: int, h: int) -> None:
        """Send only the rows y .. y + h - 1 of the frame (clipped to the panel)."""
        y0 = max(0, y)
        y1 = min(self.height, y + h)
        if y1 <= y0:
            return
        stride = self.width // 2
        self.write_cmd(_SET_COL_ADDR)
        self.write_cmd(self.col_addr[0])
        self.write_cmd(self.col_addr[1])
        self.write_cmd(_SET_ROW_ADDR)
        self.write_cmd(self.row_addr[0] + y0)
        self.write_cmd(self.row_addr[0] + y1 - 1)
        self.write_data(memoryview(self.buffer)[y0 * stride : y1 * stride])

    def lookup(self, data: list[int] | tuple[int, ...] | bytes | bytearray) -> None:
        # Load a custom greyscale table: 15 pulse widths for levels 1 to 15
        # (level 0 has none), in increasing order.
        if len(data) != 15:
            raise ValueError("lookup table needs 15 values")
        self.write_cmd(_SET_GRAYSCALE_TABLE)
        for value in data:
            self.write_cmd(value)

    def linear_lookup(self) -> None:
        # Go back to the default linear greyscale table.
        self.write_cmd(_SET_GRAYSCALE_LINEAR)

    def fill(self, col: int) -> None:
        self.framebuf.fill(col)

    def pixel(self, x: int, y: int, col: int) -> None:
        self.framebuf.pixel(x, y, col)

    def line(self, x1: int, y1: int, x2: int, y2: int, col: int) -> None:
        self.framebuf.line(x1, y1, x2, y2, col)

    def scroll(self, dx: int, dy: int) -> None:
        self.framebuf.scroll(dx, dy)
        # software scroll

    def text(self, string: str, x: int, y: int, col: int = 15) -> None:
        self.framebuf.text(string, x, y, col)

    def fill_rect(self, x: int, y: int, w: int, h: int, col: int) -> None:
        self.framebuf.fill_rect(x, y, w, h, col)

    def write_cmd(self) -> None:
        raise NotImplementedError

    def write_data(self) -> None:
        raise NotImplementedError


class SSD1327_I2C(SSD1327):
    def __init__(self, width: int, height: int, i2c: "I2C", address: int = 0x3C) -> None:
        self.i2c = i2c
        self.address = address
        self.cmd_arr = bytearray([_REG_CMD, 0])  # Co=1, D/C#=0
        self.data_list = [bytes((_REG_DATA,)), None]
        super().__init__(width, height)

    def write_cmd(self, cmd: int) -> None:
        self.cmd_arr[1] = cmd
        self.i2c.writeto(self.address, self.cmd_arr)

    def write_data(self, data_buf: bytes | bytearray | memoryview) -> None:
        self.data_list[1] = data_buf
        self.i2c.writevto(self.address, self.data_list)


class SSD1327_SPI(SSD1327):
    def __init__(
        self, width: int, height: int, spi: "SPI", dc: "Pin", res: "Pin", cs: "Pin"
    ) -> None:
        self.rate = 10000000
        dc.init(dc.OUT, value=0)
        res.init(res.OUT, value=1)
        cs.init(cs.OUT, value=1)
        self.spi = spi
        self.dc = dc
        self.res = res
        self.cs = cs
        self.reset()
        super().__init__(width, height)

    def reset(self) -> None:
        self.res.value(False)
        sleep_us(500)
        self.res.value(True)

    def write_cmd(self, cmd: int) -> None:
        self.spi.init(baudrate=self.rate, polarity=0, phase=0)
        self.cs.value(True)
        self.dc.value(False)
        self.cs.value(False)
        self.spi.write(bytearray([cmd]))
        self.cs.value(True)

    def write_data(self, buf: bytes | bytearray | memoryview) -> None:
        self.spi.init(baudrate=self.rate, polarity=0, phase=0)
        self.cs.value(True)
        self.dc.value(True)
        self.cs.value(False)
        self.spi.write(buf)
        self.cs.value(True)


class WS_OLED_128X128_SPI(SSD1327_SPI):
    def __init__(self, spi: "SPI", dc: "Pin", res: "Pin", cs: "Pin") -> None:
        super().__init__(128, 128, spi, dc, res, cs)


class WS_OLED_128X128_I2C(SSD1327_I2C):
    def __init__(self, i2c: "I2C", address: int = 0x3C) -> None:
        super().__init__(128, 128, i2c, address)
