# What the ports that receive byte by byte share: cutting what came into frames,
# and the plain-Python functions of the codec. No hardware here.
# Contract of a port: docs/superpowers/specs/2026-12-26-jacdac-port-design.md.
from micropython import const

_MAX_SIZE = const(240)
_KEEP = const(512)


def crc16(buf: bytes | bytearray, start: int, end: int) -> int:
    c = 0xFFFF
    for i in range(start, end):
        c ^= buf[i] << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c


def frame_end(buf: bytes | bytearray, start: int, n: int) -> int:
    if start + 12 > n:
        return -1
    size = buf[start + 2]
    end = start + 12 + size
    if size < 4 or end > n or buf[start] | buf[start + 1] << 8 != crc16(buf, start + 2, end):
        return -1
    return end


class BytePort:
    # A port over it sets `_uart` in start(), and may put a faster function in the
    # place of frame_end.
    _uart: "UART"
    _find_end = staticmethod(frame_end)

    def __init__(self) -> None:
        self._rx = bytearray()
        self._at = -1  # where the reading under way goes on in _rx, -1: none

    def busy(self) -> bool:
        return self._uart.any() > 0

    def poll(self, buf: bytearray) -> int:
        # Few locals: above 11 words (locals and stack), MicroPython takes the frame of
        # a function from the heap, at each call. Checked by a hardware test.
        i = self._at
        if i < 0:
            n = self._uart.any()
            if not n:  # nothing new: no scan, no allocation (the usual background path)
                return 0
            # read(n), not read(): on the stm32 port read() waits timeout_char at the end.
            self._rx.extend(self._uart.read(n))
            i = 0
        n = len(self._rx)
        pending = -1  # first place where a frame may still be arriving
        while i + 12 <= n:
            end = self._find_end(self._rx, i, n)
            if end < 0:
                if pending < 0 and max(4, n - i - 11) <= self._rx[i + 2] <= _MAX_SIZE:
                    pending = i
                i += 1
                continue
            if end - i <= 12 + _MAX_SIZE:
                buf[: end - i] = self._rx[i:end]
                self._at = end  # a whole frame: a pending start before it was noise
                return end - i
            i = end
            pending = -1
        if pending >= 0:
            i = pending
        self._rx = self._rx[max(i, n - _KEEP) :]
        self._at = -1
        return 0
