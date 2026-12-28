# The hot paths of the Jacdac codec, in viper. Shipped as a .mpy file built
# for the firmware of the same release; the port falls back to plain-Python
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


# A whole frame, after a look at the line: watches PB7 (RX) for `us`, below 1000, then
# turns PB6 (TX) push-pull, asks USART1 for the break, sends the bytes of `frame` and
# releases the line. False, and nothing done, as soon as PB7 is low: a module that
# sent its start pulse leaves the line idle 46 to 89 us before its first byte, and the
# UART holds no byte meanwhile. In one call: from Python, the time after the look let
# a module start, and at a jump of the bytecode MicroPython runs a pending Ctrl-C or
# the scheduled callbacks, the pulse already sent. Timed and bounded as pause().
# GPIOB: g[1] OTYPER, g[4] IDR, g[10] BRR (PB6 low once it leaves the UART, for the
# final break). USART1: u[6] RQR.
@micropython.viper
def start(us: int, uart, frame, n: int) -> bool:
    st = ptr32(0xE000E010)  # noqa: F821 (a viper type)
    g = ptr32(0x48000400)  # noqa: F821 (a viper type)
    r = st[1] + 1
    count = r * us // 1000
    t = st[2]
    for _ in range(count):
        if not g[4] & 0x80:
            return False
        if (t - st[2]) % r >= count:
            break
    g[10] = 0x40
    g[1] &= -65
    ptr32(0x40013800)[6] = 2  # noqa: F821 (SBKRQ)
    pause(53, 0)  # the gap after the break: 75 us in all, as from Port._frame()
    send_bytes(uart, frame, n)
    g[1] |= 0x40  # open drain again: the line is released
    return True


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


# Turns off the interrupts of the NVIC named by two masks, one bit each (`low`: 0
# to 31, `high`: 32 to 63), after giving back those an earlier call turned off:
# with 0 and 0 it only gives back. Around a frame sent from the background (see
# the port). `saved` (8 bytes, zeros at first) holds the ones turned off. NVIC:
# n[0] and n[1] ISER, n[32] and n[33] ICER (a 1 stored turns an interrupt on, or
# off). SysTick and PendSV are not in there. One function, for the size.
@micropython.viper
def irqs(saved: ptr32, low: int, high: int):  # noqa: F821 (a viper type)
    n = ptr32(0xE000E100)  # noqa: F821 (a viper type)
    n[0] = saved[0]
    n[1] = saved[1]
    low &= n[0]
    high &= n[1]
    saved[0] = low
    saved[1] = high
    n[32] = low
    n[33] = high
