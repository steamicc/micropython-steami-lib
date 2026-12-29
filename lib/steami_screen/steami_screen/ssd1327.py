"""SSD1327 display wrapper — converts RGB colors to 4-bit grayscale.

Wraps the raw SSD1327 driver so that steami_screen can pass RGB tuples
while the hardware receives grayscale values (0-15).

Usage on the STeaMi board:
    import ssd1327
    from steami_screen import SSD1327Display
    raw = ssd1327.WS_OLED_128X128_SPI(spi, dc, res, cs)
    display = SSD1327Display(raw)
"""

from steami_screen.colors import rgb_to_gray4


class SSD1327Display:
    """Thin wrapper around an SSD1327 driver that accepts RGB colors."""

    # A grey panel: Screen lifts a widget foreground over its own track
    # (STEAMI_MIN_CONTRAST), as Arduino's isColor() false.
    is_color = False

    def __init__(self, raw: "SSD1327") -> None:
        self._raw = raw
        self.width = getattr(raw, "width", 128)
        self.height = getattr(raw, "height", 128)
        # Resolve fill_rect dispatch once at init (avoids repeated hasattr)
        if hasattr(raw, "fill_rect"):
            self._fill_rect_raw = raw.fill_rect
        else:
            self._fill_rect_raw = raw.framebuf.fill_rect

    def fill(self, color: "ScreenColor") -> None:
        self._raw.fill(rgb_to_gray4(color))

    def pixel(self, x: int, y: int, color: "ScreenColor") -> None:
        self._raw.pixel(x, y, rgb_to_gray4(color))

    def text(self, string: str, x: int, y: int, color: "ScreenColor") -> None:
        self._raw.text(string, x, y, rgb_to_gray4(color))

    def line(self, x1: int, y1: int, x2: int, y2: int, color: "ScreenColor") -> None:
        self._raw.line(x1, y1, x2, y2, rgb_to_gray4(color))

    def fill_rect(self, x: int, y: int, w: int, h: int, color: "ScreenColor") -> None:
        self._fill_rect_raw(x, y, w, h, rgb_to_gray4(color))

    def native_fill(self, color: "ScreenColor") -> "tuple[FillRect, int]":
        """(fill_rect, value): the raw driver's fill_rect and the grey4 level of color.

        For many rects of one colour (the gauge arc spans): fill_rect(x, y,
        w, h, value) draws on the driver with no conversion per call.
        """
        return self._fill_rect_raw, rgb_to_gray4(color)

    def rect(self, x: int, y: int, w: int, h: int, color: "ScreenColor") -> None:
        gray = rgb_to_gray4(color)
        if hasattr(self._raw, "rect"):
            self._raw.rect(x, y, w, h, gray)
        else:
            self._raw.framebuf.rect(x, y, w, h, gray)

    def show(self) -> None:
        self._raw.show()

    def show_rows(self, y: int, h: int) -> None:
        """Send only the rows y .. y + h - 1 of the frame to the panel.

        The whole frame when the driver has no show_rows().
        """
        show_rows = getattr(self._raw, "show_rows", None)
        if show_rows:
            show_rows(y, h)
        else:
            self._raw.show()

    def draw_scaled_text(
        self, text: str, x: int, y: int, color: "ScreenColor", scale: int
    ) -> None:
        """Draw text with true pixel-scale zoom.

        Each character is rendered into a temporary 8x8 MONO_HLSB framebuf,
        then each lit pixel is expanded into a scale x scale filled rectangle
        on the display. The framebuf import is deferred to avoid breaking
        imports in CPython environments where framebuf is not available.
        """
        import framebuf

        gray = rgb_to_gray4(color)
        blit = self._fill_rect_raw

        char_buf = bytearray(8)
        fb = framebuf.FrameBuffer(char_buf, 8, 8, framebuf.MONO_HLSB)

        cx = x
        for char in text:
            fb.fill(0)
            fb.text(char, 0, 0, 1)
            for py in range(8):
                for px in range(8):
                    if fb.pixel(px, py):
                        blit(cx + px * scale, y + py * scale, scale, scale, gray)
            cx += 8 * scale
