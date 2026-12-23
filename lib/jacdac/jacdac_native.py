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
    if size < 4 or end > n or (p[start] | (p[start + 1] << 8)) != int(crc16(p, start + 2, end)):
        return -1
    return end


# A pause inside a frame: sleep_us() is wrong with interrupts off (issue #845).
# `flip` is applied to GPIOB_MODER meanwhile: 0x3000 turns PB6 (TX) from the
# UART to an output, 0 changes nothing. In here because a call lasts 10 us.
# Counts SysTick: st[1] + 1 cycles are 1 ms at any CPU frequency, st[2] counts
# down. Bounded: a stopped counter must not hang the board (time.ticks_cpu()
# can be stopped, seen on the bench).
@micropython.viper
def pause(us: int, flip: int):
    st = ptr32(0xE000E010)  # noqa: F821 (a viper type)
    moder = ptr32(0x48000400)  # noqa: F821 (a viper type)
    r = st[1] + 1
    n = r * us // 1000
    mode = moder[0]
    moder[0] = mode ^ flip
    t = st[2]
    for _ in range(n):
        if (t - st[2]) % r >= n:
            break
    moder[0] = mode


# The bytes of a frame, then its final break (PB6 low for 12 us): modules end a
# frame on it. In one call: from Python the line stayed idle 63 us in between,
# and some modules restarted (issue #849). USART1: u[7] ISR, u[10] TDR; the
# wait is bounded (a byte lasts 10 us).
@micropython.viper
def send_bytes(uart, p: ptr8, n: int):  # noqa: F821 (a viper type)
    u = ptr32(0x40013800)  # noqa: F821 (a viper type)
    for i in range(n):
        u[10] = p[i]
        for _ in range(9999):
            if u[7] & 0x40:  # TC: the byte is out
                break
    pause(12, 0x3000)
