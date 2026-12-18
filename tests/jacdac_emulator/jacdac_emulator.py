"""Jacdac module emulator for a second STeaMi board.

Plays KittenBot kit modules on the Jacdac line (UART1, 1 Mbit/s, breaks) and
takes text commands on stdin. Copy this file, emulator_core.py, jacdac_model.py
and lib/jacdac to the board, then run `jacdac_emulator.run()`.
"""

from emulator_core import Emulator, LineReader
from jacdac import Bus, frame_end, iter_packets, pack_frame, ticks_diff, ticks_ms

# A const() name with a leading underscore is not exported by jacdac on the board.
_KEEP = 512
_MAX_SIZE = 240
QUIET_MS = 2  # no answer, announce or event goes out sooner after a received byte
READ_MAX = 256  # characters read from stdin in one turn


class EmulatorBus(Bus):
    """The library Bus, but every whole frame goes to the emulator, and nothing is sent by it."""

    def __init__(self, uart, tx, tx_complete, emulator):
        super().__init__(uart, tx, tx_complete)
        self._emulator = emulator
        self.last_rx = ticks_ms()
        self._dirty = False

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
        now = ticks_ms()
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
                now,
            )
            i = end
            pending = -1  # a whole frame after it: that start was noise
        if pending >= 0:  # a tail that may still be a frame is judged when it is resolved
            i = pending
            dirty = dirty_at_pending
        self._dirty = dirty
        self._rx = buf[max(i, n - _KEEP) :]


def step(bus, emulator, reader, data, now_ms):
    """One loop turn: returns the answer lines to print. Never raises."""
    out = []
    try:
        bus.poll()
        if not bus._uart.any() and ticks_diff(now_ms, bus.last_rx) >= QUIET_MS:
            for device_id, index, command, payload in emulator.due(now_ms):
                bus._write(pack_frame(device_id, 0x00, index, command, payload))
    except Exception as error:
        out.append("LOG loop error: %r" % (error,))
    try:
        for line in reader.feed(data):
            out.append(emulator.execute(line, now_ms))  # noqa: PERF401 (one bad line, not all)
    except Exception as error:
        out.append("LOG command error: %r" % (error,))
    return out


def run():
    import select
    import sys

    from machine import UART, Pin, mem32

    uart = UART(1, 1000000, rxbuf=4096, timeout=0)
    tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
    Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)
    emulator = Emulator()
    bus = EmulatorBus(uart, tx, lambda: mem32[0x4001381C] & 0x40, emulator)  # USART1_ISR.TC
    reader = LineReader()
    stdin = select.poll()
    stdin.register(sys.stdin, select.POLLIN)
    print('READY {"protocol": 1}')
    while True:
        try:
            data = ""
            while len(data) < READ_MAX and stdin.poll(0):
                data += sys.stdin.read(1)
            for line in step(bus, emulator, reader, data, ticks_ms()):
                print(line)
        except KeyboardInterrupt:  # noqa: PERF203 (the loop must survive any turn)
            break
        except Exception as error:
            print("LOG turn error: %r" % (error,))
