# The hot paths of the Jacdac codec, in viper. Shipped as a .mpy file built
# for the firmware of the same release; jacdac.py falls back to plain-Python
# versions of the same functions when this file cannot be loaded.
import micropython


@micropython.viper
def crc16(p: ptr8, start: int, end: int) -> int:  # noqa: F821 (a viper type)
    c = 0xFFFF
    i = start
    while i < end:
        c ^= p[i] << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        i += 1
    return c


@micropython.viper
def frame_end(p: ptr8, start: int, n: int) -> int:  # noqa: F821 (a viper type)
    if start + 12 > n:
        return -1
    size = p[start + 2]
    end = start + 12 + size
    if size < 4 or end > n:
        return -1
    c = 0xFFFF
    i = start + 2
    while i < end:
        c ^= p[i] << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        i += 1
    if (p[start] | (p[start + 1] << 8)) != c:
        return -1
    return end
