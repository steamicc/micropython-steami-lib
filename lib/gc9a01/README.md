# GC9A01 MicroPython Driver

MicroPython driver for the **GC9A01 240x240 round colour TFT controller**, the screen of the STeaMi V1c.

The init sequence, the reset timing and the V1c orientation come from the Arduino driver `SteamiGC9A01` of [arduino-steami-lib](https://github.com/steamicc/arduino-steami-lib).

## Features

* 16-colour frame of 28 800 bytes: a full RGB565 frame (115 200 bytes) does not fit next to BLE
* RGB565 conversion while sending, a few rows at a time
* FrameBuffer drawing primitives: pixels, lines, rectangles, text, blit, scroll
* Colour inversion and 180° rotation, with the same commands as the Arduino driver
* Panel RAM cleared before the display turns on, so no stale content shows at boot
* Power management: display on/off

## Hardware

| Feature     | Value                                   |
| ----------- | --------------------------------------- |
| Controller  | GC9A01                                  |
| Resolution  | 240 × 240 pixels (round)                |
| Panel colour | RGB565 (65 536 colours)                |
| Frame colour | 16-colour palette (4 bits per pixel)   |
| Interface   | SPI, mode 0 at 32 MHz                   |

### Wiring (STeaMi V1c)

| Signal | STeaMi pin                       |
| ------ | -------------------------------- |
| SCK    | PA1 (`SPI(1)`)                   |
| MOSI   | PB5 (`SPI(1)`)                   |
| CS     | `Pin("CS_DISPLAY")` (PD0)        |
| D/C    | `Pin("DATA_COMMAND_DISPLAY")` (PB4) |
| Reset  | `Pin("RST_DISPLAY")` (PA12)      |

There is no backlight pin: the backlight is always on.

## Quick start

```python
from machine import SPI, Pin
from gc9a01 import GC9A01

spi = SPI(1)
display = GC9A01(
    spi,
    Pin("DATA_COMMAND_DISPLAY"),
    Pin("CS_DISPLAY"),
    Pin("RST_DISPLAY"),
)
display.init()

display.fill(0)
display.text("Hello STeaMi", 72, 116, 5)
display.show()
```

## Examples

| File                  | Description                                                    |
| --------------------- | -------------------------------------------------------------- |
| `palette.py`          | Show the 16 palette colours as a 4 x 4 grid                    |
| `framebuf_pixels.py`  | A white pixel at the centre and four coloured ones             |
| `framebuf_rects.py`   | Five nested coloured squares                                   |
| `framebuf_lines.py`   | A star pattern of lines, from red to blue and in cyan          |
| `framebuf_text.py`    | Five centred words in different colours                        |
| `framebuf_scroll.py`  | Lines of text scrolling up without end, with `scroll()`        |
| `invert.py`           | Colour inversion switched on and off every second              |
| `rotation.py`         | The picture turned by 180 degrees every 2 seconds              |
| `random_pixels.py`    | Random pixels of random colours, 50 per frame                  |

All the examples but `palette.py` come from the Arduino driver `SteamiGC9A01`
and draw the same picture, with two differences: colours are palette
indexes instead of RGB565 values, and text uses the 8x8 framebuf font instead of the 5x7
Arduino font, so it is centred with 8 pixels per character. The examples
that run without end stop with Ctrl-C and clear the screen.

```bash
mpremote soft-reset mount lib/gc9a01 run lib/gc9a01/examples/palette.py
```

## API

### Initialization

```python
display = GC9A01(spi, dc, cs, rst=None, width=240, height=240)
```

Creating the object touches no pin and no bus.

* `init()` — reset the panel (`reset()` with `rst`, `soft_reset()` without), send the init sequence, clear the screen, then turn the display on

### Reset

As for the other drivers of this library, `reset()` is the hardware reset and `soft_reset()` the software one:

* `reset()` — pulse the `rst` pin (10 ms high, 10 ms low, then high), then wait 120 ms; raises `ValueError` when the object has no `rst` pin
* `soft_reset()` — send the software reset command (SWRESET), then wait 120 ms

Both leave the controller asleep with its default registers: call `init()` to use the screen again.

### Drawing

Coordinates are in pixels; drawing outside the screen is clipped.

* `fill(i)` — fill the whole frame
* `pixel(x, y, i=None)` — set a pixel, or return its index when `i` is omitted
* `fill_rect(x, y, w, h, i)` — draw a filled rectangle
* `rect(x, y, w, h, i)` — draw a rectangle outline
* `line(x1, y1, x2, y2, i)` — draw a line
* `scroll(dx, dy)` — move the frame by `dx`, `dy` pixels; the rows and columns left behind are cleared to 0 (BLACK), as `scroll()` of the Arduino driver does, while `FrameBuffer.scroll()` alone leaves the old pixels there
* `text(s, x, y, i)` — draw text with the 8x8 framebuf font
* `blit(fb, x, y, key=-1, palette=None)` — copy a FrameBuffer, or a read-only `(buffer, w, h, format)` tuple; with a palette each source pixel is mapped through it before the key test; pixels equal to `key` are skipped

The GS4_HMSB FrameBuffer itself is `display.framebuf`, for the other FrameBuffer methods (`ellipse()`, `poly()`...).

### Display Control

* `show()` — send the frame to the screen (required after drawing)
* `show_rows(y, h)` — send only the rows `y` .. `y + h - 1` (about `h / 240` of a `show()`; used by `steami_screen` `scroll()`)
* `invert(invert)` — show the colours inverted (`True`) or as drawn (`False`); the frame is not changed and no `show()` is needed
* `rotate(rotate)` — turn the picture by 180° (`True`) or back (`False`), then send the frame again (no `show()` needed)

`invert()` and `rotate()` send the same commands as `invert()` and `rotate()` of the Arduino driver `SteamiGC9A01`. The V1c panel is IPS: its colours are right with the controller inversion on, so `invert(False)` sends INVON (0x21) and `invert(True)` INVOFF (0x20). `rotate()` writes MADCTL (0x36): `ORIENT_NORMAL` (0x08, BGR, the V1c orientation of `init()`) or `ORIENT_ROTATED` (0xC8, MY | MX | BGR). `init()` sets both back to normal.

`show()` takes about 74 ms (see Memory) and is not synchronised with the panel refresh: the tearing-effect (TE) output of the GC9A01 is not wired on the STeaMi V1c, so a fast animation can tear.

### Power Management

* `power_off()` — turn the display off and put the controller to sleep
* `power_on()` — wake the controller and turn the display on

## Palette

Colours are palette indexes (0 to 15), not RGB values. The palette is `gc9a01.PALETTE`:

| Index | Name       | RGB             |
| ----- | ---------- | --------------- |
| 0     | BLACK      | (0, 0, 0)       |
| 1     | GRID_DARK  | (51, 51, 51)    |
| 2     | DARK       | (102, 102, 102) |
| 3     | GRAY       | (153, 153, 153) |
| 4     | LIGHT      | (187, 187, 187) |
| 5     | WHITE      | (255, 255, 255) |
| 6     | GREEN      | (119, 255, 119) |
| 7     | RED        | (255, 85, 85)   |
| 8     | BLUE       | (85, 85, 255)   |
| 9     | YELLOW     | (255, 255, 85)  |
| 10    | CYAN       | (85, 255, 255)  |
| 11    | MAGENTA    | (255, 85, 255)  |
| 12    | ORANGE     | (255, 165, 0)   |
| 13    | DARK_GREEN | (0, 128, 0)     |
| 14    | DARK_RED   | (128, 0, 0)     |
| 15    | DARK_BLUE  | (0, 0, 128)     |

`gc9a01.PALETTE_RGB565` holds the same colours in RGB565, byte-swapped so that `framebuf` (little-endian words) stores them high byte first, as the panel reads them.

## Memory

| Buffer           | Size         |
| ---------------- | ------------ |
| Frame (GS4_HMSB) | 28 800 bytes |
| RGB565 strip (16 rows) | 7 680 bytes |
| Palette (RGB565) | 32 bytes     |

All buffers are allocated by the constructor, so a lack of RAM shows up when the object is created. Create the display early in the program, before the heap gets fragmented.

`show()` converts 16 rows at a time into the strip buffer and sends each strip over SPI (15 writes of 7 680 bytes; each write stays under the 65 535-byte DMA limit). CS stays low for the whole frame.

The conversion is a `@micropython.viper` function that looks up the RGB565 word of each pixel in the palette and writes it into the strip. The bytes are the same as with the `FrameBuffer.blit()` through a palette it replaced. Measured on the V1c (STM32WB55 at 64 MHz, MicroPython 1.29), per strip of 16 rows:

| Step                              | Time   |
| --------------------------------- | ------ |
| Conversion, viper                 | 3.6 ms |
| Conversion, palette blit (before) | 7.1 ms |
| SPI write at 16 MHz (before)      | 3.9 ms |
| SPI write at 32 MHz               | 2.0 ms |

A whole `show()` took 167 ms with the blit at 16 MHz and takes 74 ms with the viper conversion at 32 MHz, measured on the V1c (15 strips of 3.6 + 2.0 ms add up to 84 ms; the board measured less).

The SPI clock is `BAUDRATE` in `gc9a01/const.py`: 32 MHz, the SPI1 maximum on the STeaMi (64 MHz PCLK2 / 2), checked on a V1c (identical pixels under a webcam, all V1c hardware tests pass). If a panel shows errors at that speed, set it back to 16 MHz (`16_000_000`), the speed used before.
