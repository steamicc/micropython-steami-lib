"""Jacdac module emulator for a second STeaMi board.

Plays KittenBot kit modules on the Jacdac line (UART1, 1 Mbit/s, breaks) and
takes text commands on stdin. Copy this file, emulator_core.py, jacdac_model.py
and lib/jacdac to the board, then run `jacdac_emulator.run()`.
"""

from emulator_core import NOTHING, PROTOCOL, Emulator, LineReader, Output
from jacdac import (
    Bus,
    Pin,
    frame_end,
    iter_packets,
    pack_frame,
    pause,
    send_bytes,
    sleep_us,
    ticks_diff,
    ticks_ms,
)

# A const() name with a leading underscore is not exported by jacdac on the board.
_KEEP = 512
_MAX_SIZE = 240
QUIET_MS = 2  # no answer, announce or event goes out sooner after a received byte
READ_MAX = 256  # characters read from stdin in one turn


class EmulatorBus(Bus):
    """The library Bus, but every whole frame goes to the emulator, and nothing is sent by it."""

    def __init__(self, uart, tx, emulator):
        super().__init__(uart, tx)
        self._emulator = emulator
        self.last_rx = ticks_ms()
        self.now_ms = 0  # the emulator's clock, set by step(): not the ticks
        self._dirty = False

    def _write(self, frame):
        # Bus._write without disable_irq(): the REPL UART (LPUART1, no FIFO) would lose the
        # command characters arriving during a frame. The cut only mitigates KittenBot module
        # restarts (issue #784), which the emulator does not have. A PC test compares the two.
        for _ in range(3):  # let a frame being received end first
            self.poll()
            if not self._uart.any():
                break
            sleep_us(100)
        tx = self._tx
        tx.init(Pin.ALT, Pin.PULL_UP, value=0, alt=Pin.AF7_USART1)
        self._uart.sendbreak()
        pause(35, 0)
        send_bytes(self._uart, frame, len(frame))  # and the final break
        tx.init(Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)

    def _poll(self):
        if self._uart.any():
            self.last_rx = ticks_ms()
        Bus._poll(self)

    def _scan(self):
        buf = self._rx
        n = len(buf)
        i = 0
        pending = -1  # first place where a frame may still be arriving
        dirty = self._dirty  # bytes other than 0x00 skipped since the last whole frame
        dirty_at_pending = False
        while i + 12 <= n:
            end = frame_end(buf, i, n)
            if end < 0:
                if pending < 0 and 4 <= buf[i + 2] <= _MAX_SIZE and i + 12 + buf[i + 2] > n:
                    pending = i
                    dirty_at_pending = dirty
                if buf[i]:  # break bytes are 0x00: anything else is a lost or broken frame
                    dirty = True
                i += 1
                continue
            if dirty:  # one run of skipped bytes, one count
                self._emulator.bad_crc()
                dirty = False
            self._emulator.receive(
                buf[i + 3],
                bytes(buf[i + 4 : i + 12]),
                [(p[2], p[3], p[4]) for p in iter_packets(buf, i, end)],
                buf[i] | buf[i + 1] << 8,
                self.now_ms,
            )
            i = end
            pending = -1  # a whole frame after it: that start was noise
        if pending >= 0:  # a tail that may still be a frame is judged when it is resolved
            i = pending
            dirty = dirty_at_pending
        self._dirty = dirty
        self._rx = buf[max(i, n - _KEEP) :]


def step(bus, emulator, reader, data, now_ms):
    """One loop turn: returns the lines to print. Never raises.

    `now_ms` is the emulator's clock (a monotonic count of ms); the quiet rule reads the
    ticks of the bus. An idle turn allocates nothing and returns NOTHING.
    """
    out = None
    bus.now_ms = now_ms
    try:
        bus.poll()
        if not bus._uart.any() and ticks_diff(ticks_ms(), bus.last_rx) >= QUIET_MS:
            for device_id, index, command, payload in emulator.due(now_ms):
                bus._write(pack_frame(device_id, 0x00, index, command, payload))
    except Exception as error:
        out = ["LOG loop error: %r" % (error,)]
    if data:
        try:
            for line in reader.feed(data):
                answer = emulator.execute(line, now_ms)
                if out is None:
                    out = [answer]
                else:
                    out.append(answer)
        except Exception as error:
            if out is None:
                out = []
            out.append("LOG command error: %r" % (error,))
    return out or NOTHING


def _ready(poller):
    for _ in poller.ipoll(0):  # ipoll, not poll: no list built on every turn
        return True
    return False


def _read_char(source):
    """One character from stdin; a byte above 0x7F (line noise) becomes "?"."""
    char = source.read(1)
    if isinstance(char, str):
        return char
    if not char:
        return ""
    return chr(char[0]) if char[0] < 0x80 else "?"


def run():
    import select
    import sys

    from machine import UART, Pin

    uart = UART(1, 1000000, rxbuf=4096, timeout=0)
    tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
    Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)
    emulator = Emulator()
    bus = EmulatorBus(uart, tx, emulator)
    reader = LineReader()
    output = Output()
    poller = select.poll()
    poller.register(sys.stdin, select.POLLIN)
    # Bytes, not text: a text read of a byte above 0x7F waits for UTF-8 continuation bytes.
    source = getattr(sys.stdin, "buffer", sys.stdin)
    # The core compares times as plain differences: give it a count of ms that does not
    # wrap (ticks_ms() wraps at 2**30 ms on the board, which would stop the announces).
    now = 0
    last = ticks_ms()
    print('READY {"protocol": %d}' % PROTOCOL)
    while True:
        try:
            data = ""
            while len(data) < READ_MAX and _ready(poller):
                data += _read_char(source)
            tick = ticks_ms()
            now += ticks_diff(tick, last)
            last = tick
            for line in step(bus, emulator, reader, data, now):
                output.put(line)
            # A write blocks at 115200 baud: a long answer leaves a piece per turn, so
            # that the gets of the tested board are still answered in time.
            piece = output.piece()
            if piece:
                sys.stdout.write(piece)
        except KeyboardInterrupt:  # noqa: PERF203 (the loop must survive any turn)
            break
        except Exception as error:
            output.put("LOG turn error: %r" % (error,))
