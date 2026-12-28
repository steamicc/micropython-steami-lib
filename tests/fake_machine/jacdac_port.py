"""A Jacdac port that works on whole frames, for the tests on the PC.

It follows the contract of docs/superpowers/specs/2026-12-26-jacdac-port-design.md
the way a port written over a C driver would: no bytes, no breaks, no pins. The
cable and its modules are those of jacdac_line.FakeLine.

As a real driver, it does not give back the frames it sends.
"""

from tests.fake_machine.jacdac_line import crc16 as _crc16

FRAME_MAX = 252  # 12 bytes of header, 240 of packets
_HEADER = 12


def crc16(buf, start, end):
    return _crc16(buf[start:end])


def _valid(data):
    size = _HEADER + data[2] if len(data) >= _HEADER else 0
    return (
        len(data) == size <= FRAME_MAX
        and data[2] >= 4
        and data[0] | data[1] << 8 == crc16(data, 2, size)
    )


class Port:
    """The end of a FakeLine, seen as a port.

    For the tests: `sent` lists the (frame, background) sent, `receiving` is what
    busy() tells, and has_background=False makes a port with no way to call back.
    """

    def __init__(self, line, has_background=True):
        self.sent = []
        self.receiving = False
        self._line = line
        self._has_background = has_background
        self._started = False
        self._frames = []
        self._batch = 0  # frames still to give in the reading under way
        self._callback = None
        self._period_ms = 0
        self._next = 0
        self._running = False
        line.port = self

    # -- the contract
    def start(self):
        assert not self._started, "start() called twice"
        self._started = True

    def send(self, frame, background=False, force=False):
        # Never refuses, so `force` changes nothing.
        data = bytes(frame)
        self.sent.append((data, background))
        self._line.transmit(data, echo=False)

    def poll(self, buf):
        if self._batch < 0:  # the end of a reading: told once
            self._batch = 0
            return 0
        if self._batch == 0:
            self._batch = len(self._frames)
            if self._batch == 0:
                return 0
        self._batch = self._batch - 1 or -1
        frame = self._frames.pop(0)
        buf[: len(frame)] = frame
        return len(frame)

    def busy(self):
        return self.receiving

    def device_id(self):
        return b"\x31\x32\x33\x34\x35\x36\x37\x38"

    def background(self, callback, period_ms):
        if not self._has_background:
            return False
        self._callback = callback
        self._period_ms = period_ms
        self._next = self._line.clock.ticks_ms() + period_ms
        return True

    # -- the side of the line
    def deliver(self, data):
        """Bytes of one frame, whole or damaged, reach the board."""
        if _valid(data):
            self._frames.append(bytes(data))

    def tick(self):
        """The clock moved: run the callback when due, never inside itself."""
        now = self._line.clock.ticks_ms()
        if self._callback is None or self._running or now < self._next:
            return
        self._next = now + self._period_ms
        self._running = True
        try:
            self._callback()
        finally:
            self._running = False
