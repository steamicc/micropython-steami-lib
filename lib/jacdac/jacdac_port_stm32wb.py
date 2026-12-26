# The Jacdac port of the STeaMi (STM32WB55): USART1 on PB6 (TX) and PB7 (RX).
# Contract of a port: docs/superpowers/specs/2026-12-26-jacdac-port-design.md.
from jacdac_byteport import BytePort
from machine import UART, Pin, Timer, disable_irq, enable_irq, mem32, unique_id

try:
    from jacdac_native import crc16, frame_end, pause, send_bytes

    NATIVE = True
except (ImportError, ValueError) as error:
    from jacdac_byteport import crc16, frame_end  # noqa: F401 (crc16: for jacdac.py)

    NATIVE = False
    if isinstance(error, ValueError):
        # A .mpy file built for another firmware: the plain-Python versions run.
        print(  # noqa: T201 (coded messages)
            "[STeaMi] Jacdac: native code not loadable, update the firmware for speed (J03)"
        )

    def pause(us: int, flip: int) -> None:
        # No wait: the accesses themselves last about as long as the final pulse.
        mem32[0x48000400] ^= flip
        mem32[0x48000400] ^= flip

    def send_bytes(uart: "UART", frame: bytes, n: int) -> None:
        uart.write(frame)  # returns once the last byte is out
        pause(12, 0x3000)


class Port(BytePort):
    _find_end = staticmethod(frame_end)

    def start(self) -> None:
        self._uart = UART(1, 1000000, rxbuf=4096, timeout=0)
        self._tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)

    def device_id(self) -> bytes:
        return unique_id()[:8]

    def send(self, frame: bytes, background: bool = False) -> None:
        tx = self._tx
        # Interrupts off until the line is released. KittenBot modules restart
        # under board traffic (issue #784, cause in the modules): fewer with
        # interrupts off (bench: 20 restarts in 30 s at 100 frames/s, then 7).
        # Not in the background: the REPL UART has no FIFO, a file sent to the
        # board meanwhile would lose bytes and hang it.
        state = None if background else disable_irq()
        try:
            tx.init(Pin.ALT, Pin.PULL_UP, value=0, alt=Pin.AF7_USART1)
            self._uart.sendbreak()
            pause(35, 0)  # not sleep_us(): wrong with interrupts off
            # With the final break: STM32 modules end a frame on the framing error it
            # causes. PB6 (TX) turns from the UART to a low output and back.
            send_bytes(self._uart, frame, len(frame))
            tx.init(Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        finally:
            if not background:
                enable_irq(state)

    def background(self, callback: "JacdacBackground", period_ms: int) -> bool:
        from micropython import schedule

        def scheduled(_):
            callback()

        def tick(_):
            try:
                schedule(scheduled, None)
            except RuntimeError:  # schedule queue full: the next tick polls
                pass

        self._timer = Timer(-1, mode=Timer.PERIODIC, period=period_ms, callback=tick)
        return True
