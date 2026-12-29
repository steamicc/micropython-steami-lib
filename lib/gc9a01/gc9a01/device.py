from time import sleep_ms

import framebuf
import micropython
from micropython import const

from gc9a01.const import BAUDRATE, HEIGHT, INIT_SEQUENCE, PALETTE_RGB565, WIDTH

# standard commands (MIPI DCS)
_SWRESET = const(0x01)
_SLPIN = const(0x10)
_SLPOUT = const(0x11)
_INVOFF = const(0x20)
_INVON = const(0x21)
_DISPOFF = const(0x28)
_DISPON = const(0x29)
_CASET = const(0x2A)
_RASET = const(0x2B)
_RAMWR = const(0x2C)
_MADCTL = const(0x36)

# MADCTL (memory access control) bits
_MAD_MY = const(0x80)
_MAD_MX = const(0x40)
_MAD_BGR = const(0x08)

# MADCTL values of rotate(), as GC9A01_ORIENT_* of the Arduino driver: the
# V1c orientation of INIT_SEQUENCE, and the same turned by 180 degrees
_ORIENT_NORMAL = const(_MAD_BGR)
_ORIENT_ROTATED = const(_MAD_MY | _MAD_MX | _MAD_BGR)

# rows converted to RGB565 per SPI write in show(): 16 rows of 240 pixels
# take 7680 bytes, well below the 65535-byte DMA limit
_STRIP_ROWS = const(16)

# delays (milliseconds)
_RESET_PULSE_MS = const(10)
_RESET_DELAY_MS = const(120)
_SLEEP_DELAY_MS = const(120)
_DISPON_DELAY_MS = const(20)


@micropython.viper
def _to_rgb565(
    frame: ptr8,  # noqa: F821 (a viper type, resolved by the board compiler)
    start: int,
    rows: int,
    width: int,
    palette: ptr16,  # noqa: F821
    strip: ptr16,  # noqa: F821
):
    """Convert rows of a GS4_HMSB frame to RGB565 through the palette.

    frame has (width + 1) // 2 bytes per row, even x in the high nibble;
    the rows converted start at byte start. palette holds the 16 RGB565
    words as an RGB565 FrameBuffer stores them, so each pixel's two bytes
    are copied as they are and the strip comes out in panel order, as the
    palette blit gave. An odd width's last byte holds one pixel: its low
    nibble is padding and gives no pixel. rows * width words are written
    from the start of strip: viper has no bounds check, so the caller
    keeps rows within the strip and the frame.
    """
    pairs = width >> 1
    stride = (width + 1) >> 1
    j = 0
    r = 0
    while r < rows:
        for k in range(start, start + pairs):
            b = frame[k]
            strip[j] = palette[b >> 4]
            strip[j + 1] = palette[b & 15]
            j += 2
        if width & 1:
            strip[j] = palette[frame[start + pairs] >> 4]
            j += 1
        start += stride
        r += 1


class GC9A01(object):
    """GC9A01 round colour TFT on SPI, with a 16-colour frame.

    The frame is a GS4_HMSB FrameBuffer: each pixel is an index into
    PALETTE (const.py). show() converts it to RGB565 a few rows at a time,
    through a small reused strip buffer, so a full RGB565 frame never sits
    in RAM. Creating the object touches no pin and no bus: call init().
    """

    def __init__(
        self,
        spi: "SPI",
        dc: "Pin",
        cs: "Pin",
        rst: "Pin | None" = None,
        width: int = WIDTH,
        height: int = HEIGHT,
    ) -> None:
        self.spi = spi
        self.dc = dc
        self.cs = cs
        self.rst = rst
        self.width = width
        self.height = height
        self.buffer = bytearray((width + 1) // 2 * height)
        self.framebuf = framebuf.FrameBuffer(self.buffer, width, height, framebuf.GS4_HMSB)
        self._rows = min(_STRIP_ROWS, height)
        self._strip = bytearray(width * 2 * self._rows)
        # The 16 RGB565 words of the palette, stored by an RGB565 FrameBuffer
        # (native little-endian words): the bytes the panel expects.
        self._palette = bytearray(32)
        palette = framebuf.FrameBuffer(self._palette, 16, 1, framebuf.RGB565)
        for i, word in enumerate(PALETTE_RGB565):
            palette.pixel(i, 0, word)
        self._cmd = bytearray(1)

    # ----- bus -----

    def _begin(self):
        self.spi.init(baudrate=BAUDRATE, polarity=0, phase=0)

    def _write(self, cmd, data=None):
        # CS must already be low: D/C low for the command, high for its data.
        self.dc.value(0)
        self._cmd[0] = cmd
        self.spi.write(self._cmd)
        if data:
            self.dc.value(1)
            self.spi.write(data)

    def _command(self, cmd, data=None):
        self.cs.value(0)
        self._write(cmd, data)
        self.cs.value(1)

    def reset(self) -> None:
        """Hardware reset: pulse the rst pin. ValueError without one.

        Without an rst pin, soft_reset() resets the panel instead. Either
        leaves it asleep with its default registers: call init() again.
        """
        rst = self.rst
        if rst is None:
            raise ValueError("no rst pin: use soft_reset()")
        rst.init(rst.OUT, value=1)
        sleep_ms(_RESET_PULSE_MS)
        rst.value(0)
        sleep_ms(_RESET_PULSE_MS)
        rst.value(1)
        sleep_ms(_RESET_DELAY_MS)

    def soft_reset(self) -> None:
        """Software reset: the SWRESET command, then its 120 ms wait.

        Leaves the panel asleep with its default registers: call init() again.
        """
        self._begin()
        self._command(_SWRESET)
        sleep_ms(_RESET_DELAY_MS)

    def init(self) -> None:
        """Reset and set up the panel, send a cleared frame, then DISPON.

        The reset is reset() with an rst pin, else soft_reset(). The panel
        RAM is cleared before the display turns on, so its power-on content
        never shows.
        """
        self.cs.init(self.cs.OUT, value=1)
        self.dc.init(self.dc.OUT, value=0)
        if self.rst is None:
            self.soft_reset()
        else:
            self._begin()
            self.reset()
        seq = memoryview(INIT_SEQUENCE)
        i = 0
        while i < len(seq):
            n = seq[i + 1]
            self._command(seq[i], seq[i + 2 : i + 2 + n])
            i += 2 + n
        self._command(_SLPOUT)
        sleep_ms(_SLEEP_DELAY_MS)
        self.fill(0)
        self.show()
        self._command(_DISPON)
        sleep_ms(_DISPON_DELAY_MS)

    def power_off(self) -> None:
        self._begin()
        self._command(_DISPOFF)
        self._command(_SLPIN)
        # SLPOUT must not follow SLPIN within 120 ms
        sleep_ms(_SLEEP_DELAY_MS)

    def power_on(self) -> None:
        self._begin()
        self._command(_SLPOUT)
        sleep_ms(_SLEEP_DELAY_MS)
        self._command(_DISPON)

    def invert(self, invert: bool) -> None:
        """Show the colours inverted (True) or as drawn (False).

        Same commands as GC9A01::invert() of the Arduino driver: the V1c
        panel is IPS, its colours are right with the controller inversion
        on, so invert(False) sends INVON and invert(True) INVOFF. The frame
        is not changed and no show() is needed. init() sets it back to False.
        """
        self._begin()
        self._command(_INVOFF if invert else _INVON)

    def rotate(self, rotate: bool) -> None:
        """Turn the picture by 180 degrees (True) or back (False), then show().

        Same MADCTL values as GC9A01::rotate() of the Arduino driver:
        _ORIENT_ROTATED or _ORIENT_NORMAL (the V1c orientation of init()).
        MADCTL only changes how new data is written to the panel RAM, so the
        frame is sent again and the picture turns right away. init() sets it
        back to False.
        """
        self._begin()
        self._command(_MADCTL, bytes((_ORIENT_ROTATED if rotate else _ORIENT_NORMAL,)))
        self.show()

    def show(self) -> None:
        """Send the whole frame, converted to RGB565 strip by strip."""
        self.show_rows(0, self.height)

    def show_rows(self, y: int, h: int) -> None:
        """Send only the rows y .. y + h - 1 (clipped to the panel), strip by strip."""
        y0 = max(0, y)
        y1 = min(self.height, y + h)
        if y1 <= y0:
            return
        spi = self.spi
        rows = self._rows
        strip = self._strip
        frame = self.buffer
        palette = self._palette
        width = self.width
        stride = (width + 1) // 2
        window = bytearray(4)
        self._begin()
        self.cs.value(0)
        # Window 0..width-1 x y0..y1-1: start, end high byte first.
        window[0] = window[1] = 0
        window[2] = (self.width - 1) >> 8
        window[3] = (self.width - 1) & 0xFF
        self._write(_CASET, window)
        window[0] = y0 >> 8
        window[1] = y0 & 0xFF
        window[2] = (y1 - 1) >> 8
        window[3] = (y1 - 1) & 0xFF
        self._write(_RASET, window)
        self._write(_RAMWR)
        self.dc.value(1)
        row_bytes = width * 2
        for r in range(y0, y1, rows):
            # Rows r..r+n-1 of the frame, through the palette, into the
            # strip: its bytes are already in panel order. The last strip
            # may be short (n < rows): only its n rows are converted and sent.
            n = min(rows, y1 - r)
            _to_rgb565(frame, r * stride, n, width, palette, strip)
            if n < rows:
                spi.write(memoryview(strip)[: n * row_bytes])
            else:
                spi.write(strip)
        self.cs.value(1)

    # ----- drawing (colours are palette indexes 0-15) -----

    def fill(self, i: int) -> None:
        self.framebuf.fill(i)

    def pixel(self, x: int, y: int, i: int | None = None) -> int | None:
        if i is None:
            return self.framebuf.pixel(x, y)
        self.framebuf.pixel(x, y, i)
        return None

    def fill_rect(self, x: int, y: int, w: int, h: int, i: int) -> None:
        self.framebuf.fill_rect(x, y, w, h, i)

    def rect(self, x: int, y: int, w: int, h: int, i: int) -> None:
        self.framebuf.rect(x, y, w, h, i)

    def line(self, x1: int, y1: int, x2: int, y2: int, i: int) -> None:
        self.framebuf.line(x1, y1, x2, y2, i)

    def scroll(self, dx: int, dy: int) -> None:
        """Move the frame by dx, dy pixels; the freed rows and columns become 0.

        As GC9A01::scroll() of the Arduino driver, the area left behind is
        cleared to index 0 (BLACK): FrameBuffer.scroll() alone would leave
        the old pixels there. A shift of a whole width or height clears the
        frame.
        """
        fb = self.framebuf
        fb.scroll(dx, dy)
        width = self.width
        height = self.height
        if dy > 0:
            fb.fill_rect(0, 0, width, dy, 0)
        elif dy < 0:
            fb.fill_rect(0, height + dy, width, -dy, 0)
        if dx > 0:
            fb.fill_rect(0, 0, dx, height, 0)
        elif dx < 0:
            fb.fill_rect(width + dx, 0, -dx, height, 0)

    def text(self, s: str, x: int, y: int, i: int) -> None:
        self.framebuf.text(s, x, y, i)

    def blit(
        self, fb: "BlitSource", x: int, y: int, key: int = -1, palette: "BlitSource | None" = None
    ) -> None:
        """Copy fb (a FrameBuffer or a (buf, w, h, fmt[, stride]) tuple) at x, y.

        With a palette, each source pixel value is looked up in it first:
        palette is applied before the key test, so a pixel whose mapped
        colour equals key is skipped.
        """
        self.framebuf.blit(fb, x, y, key, palette)
