# The Jacdac port of the STeaMi (STM32WB55): USART1 on PB6 (TX) and PB7 (RX).
# Contract of a port: docs/superpowers/specs/2026-12-26-jacdac-port-design.md.
from jacdac_byteport import BytePort
from machine import UART, Pin, Timer, disable_irq, enable_irq, mem32, unique_id

try:
    from jacdac_native import crc16, frame_end, irqs, pause, quiet, send_bytes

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

    def irqs(saved: bytearray, low: int, high: int) -> None:
        pass  # a background frame keeps its interrupts on, as before


_saved = bytearray(8)  # the interrupts turned off for a background frame
# Silence asked on the line before a frame, in us (below 1000). 0: no look at the
# line, only the bytes waiting, as before.
QUIET_US = 100


class Port(BytePort):
    _find_end = staticmethod(frame_end)

    def start(self) -> None:
        self._uart = UART(1, 1000000, rxbuf=4096, timeout=0)
        self._tx = Pin("JACDAC_DATA_TX", Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)
        Pin("JACDAC_DATA_RX", Pin.ALT, Pin.PULL_UP, alt=Pin.AF7_USART1)

    def device_id(self) -> bytes:
        return unique_id()[:8]

    def busy(self) -> bool:
        # A module is silent 46 to 89 us between its start pulse and its first
        # byte, and poll() took the byte of the pulse: no byte waits then. So
        # the line itself is watched, and the bytes counted around the look (an
        # interrupt may hide a pulse of 10 us). Bytes that waited before say
        # nothing of the line now: the event handler of a module cannot read
        # them. Without native code (the simulator), the old test.
        n = self._uart.any()
        if not (NATIVE and QUIET_US):
            return n > 0
        return not quiet(QUIET_US) or self._uart.any() != n

    def send(self, frame: bytes, background: bool = False) -> None:
        # Interrupts off until the line is released: real modules restart on a
        # silence of 60 us inside a frame, between two bytes or before the final
        # break (bench of 2026-12-27, issue #916; also #784).
        # In the background, all off but the one of the serial port: the REPL
        # UART has no FIFO, a file sent to the board meanwhile would lose bytes
        # and hang it. SysTick goes on too. Both last a few microseconds.
        # MicroPython raises a pending Ctrl-C at a jump of the bytecode: no test
        # between disable_irq() and its try, nor in a finally, or the interrupts
        # could stay off. Hence the two branches and _frame().
        if background:
            state = disable_irq()
            try:
                irqs(_saved, -1, -33)  # all but LPUART1, number 37: the serial port
                enable_irq(state)
                self._frame(frame)
            finally:
                irqs(_saved, 0, 0)
                enable_irq(state)
        else:
            state = disable_irq()
            try:
                self._frame(frame)
            finally:
                enable_irq(state)

    def _frame(self, frame):
        tx = self._tx
        uart = self._uart
        n = len(frame)
        tx.init(Pin.ALT, Pin.PULL_UP, value=0, alt=Pin.AF7_USART1)
        uart.sendbreak()
        # 73 us from the break to the first byte, measured (60 to 89 by the
        # Jacdac specification): 45 here, and as little else as possible, so
        # the UART and the length are read before the break. Not sleep_us():
        # wrong with interrupts off.
        pause(45, 0)
        # With the final break: STM32 modules end a frame on the framing error it
        # causes. PB6 (TX) turns from the UART to a low output and back.
        send_bytes(uart, frame, n)
        tx.init(Pin.ALT_OPEN_DRAIN, Pin.PULL_UP, alt=Pin.AF7_USART1)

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
