# The Jacdac port of the micro:bit V2, on pin12: `_jacdac`, a C module of its firmware,
# holds the driver of MakeCode (pxt-jacdac). It makes the breaks, checks the CRC of what
# comes and tries again after a collision. The official firmware does not have it.
# Contract of a port: docs/superpowers/specs/2026-12-26-jacdac-port-design.md.
import sys

import _jacdac
from _jacdac import crc16  # noqa: F401 (for jacdac.py)


class Port:
    start = staticmethod(_jacdac.start)
    poll = staticmethod(_jacdac.poll)
    device_id = staticmethod(_jacdac.device_id)

    def send(self, frame: bytes, background: bool = False, force: bool = False) -> None:
        # The driver waits for silence by itself and never refuses: `force` changes nothing.
        # It answers False when its queue is full: the frame is lost, and not sent again.
        _jacdac.send(frame)

    def busy(self) -> bool:
        return False  # the driver waits for a free line by itself

    def background(self, callback: "JacdacBackground", period_ms: int) -> bool:
        from microbit import run_every

        def safe():
            # run_every() stops for good on an error: no more announce, and the modules
            # act as if no board were there.
            try:
                callback()
            except Exception as error:
                sys.print_exception(error)

        self._timer = run_every(safe, ms=period_ms)
        return True
