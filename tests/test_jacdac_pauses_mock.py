"""Mock tests of the pauses inside a Jacdac frame, timed on SysTick (issue #845)."""

import builtins
import importlib

import pytest

from tests.fake_machine.jacdac_line import FakeClock, FakeLine, cleanup_jacdac, load_jacdac

RELOAD = 63999  # 1 ms at 64 MHz
UART, OUTPUT = 0xFFFFEFFF, 0xFFFFDFFF  # GPIOB_MODER, with PB6 on the UART or an output


class FakeSysTick:
    """SysTick registers as bytes: the counter goes down by `step` cycles at each read of it."""

    def __init__(self, value, reload=RELOAD, step=20):
        self.reload = reload
        self.value = value
        self.step = step
        self.cycles = 0  # elapsed

    def __len__(self):
        return 16

    def __getitem__(self, i):
        if i == 8:  # first byte of the counter word: time goes by
            self.cycles += self.step
            self.value = (self.value - self.step) % (self.reload + 1)
        word = (7, self.reload, self.value, 0)[i // 4]
        return word >> 8 * (i % 4) & 0xFF


class FakeModer:
    """The GPIOB_MODER register as bytes: logs each word stored, with the cycles elapsed."""

    def __init__(self, systick):
        self.systick = systick
        self.data = bytearray(UART.to_bytes(4, "little"))
        self.log = []

    def __len__(self):
        return 4

    def __getitem__(self, i):
        return self.data[i]

    def __setitem__(self, i, value):
        self.data[i] = value
        if i == 3:
            self.log.append((int.from_bytes(self.data, "little"), self.systick.cycles))


@pytest.fixture
def pause(monkeypatch):
    """The native pause, run on a FakeSysTick in place of the registers."""
    load_jacdac()
    native = importlib.import_module("jacdac_native")
    word_view = builtins.ptr32

    def run(systick, us, moder=None, flip=0):
        registers = {0xE000E010: systick, 0x48000400: moder or FakeModer(systick)}

        def ptr32(address):
            return word_view(registers[address])

        monkeypatch.setattr(builtins, "ptr32", ptr32)
        native.pause(us, flip)

    yield run
    cleanup_jacdac()


@pytest.mark.parametrize("us", [12, 45])
@pytest.mark.parametrize("value", [60000, 100])  # 100: the counter wraps during the pause
def test_pause_lasts_the_time_asked_mock(pause, us, value):
    systick = FakeSysTick(value)
    pause(systick, us)
    assert us * 64 <= systick.cycles <= us * 64 + 60


def test_pause_follows_the_cpu_frequency_mock(pause):
    systick = FakeSysTick(20000, reload=31999)  # 1 ms at 32 MHz
    pause(systick, 45)
    assert 45 * 32 <= systick.cycles <= 45 * 32 + 60


def test_pause_ends_when_the_counter_is_stopped_mock(pause):
    """Interrupts are off: a wait without end would hang the board."""
    pause(FakeSysTick(1000, step=0), 45)


def test_gap_leaves_the_pin_modes_alone_mock(pause):
    systick = FakeSysTick(60000)
    moder = FakeModer(systick)
    pause(systick, 45, moder)
    assert {word for word, _ in moder.log} == {UART}


def test_final_pulse_lasts_the_time_asked_mock(pause):
    systick = FakeSysTick(60000)
    moder = FakeModer(systick)
    pause(systick, 12, moder, 0x3000)
    (low, start), (high, end) = moder.log
    assert (low, high) == (OUTPUT, UART)
    assert 12 * 64 <= end - start <= 12 * 64 + 60


class FakeUsart:
    """USART1 as bytes. ISR (word 7) gives TC at the sixth look after a byte; the bytes
    stored in TDR (word 10) are logged."""

    def __init__(self, moder):
        self.moder = moder
        self.looks = 0
        self.sent = []
        self.complete = True
        self.completed_at = None  # stores to MODER already made when TC was seen

    def __len__(self):
        return 48

    def __getitem__(self, i):
        if i == 28:
            self.looks += 1
            self.complete = self.looks >= 6
            if self.complete and self.completed_at is None:
                self.completed_at = len(self.moder.log)
            return 0x40 * self.complete
        return 0

    def __setitem__(self, i, value):
        if i == 40:
            assert self.complete, "a byte written while the last one goes out"
            self.sent.append(value)
            self.looks = 0
            self.complete = False
            self.completed_at = None


def test_bytes_then_final_pulse_in_one_native_call_mock(monkeypatch):
    """Python calls between the last byte and the final pulse last 63 us, and some modules
    restart when that idle time is long (issue #849)."""
    load_jacdac()
    try:
        native = importlib.import_module("jacdac_native")
        systick = FakeSysTick(60000)
        moder = FakeModer(systick)
        usart = FakeUsart(moder)
        registers = {0xE000E010: systick, 0x48000400: moder, 0x40013800: usart}
        word_view = builtins.ptr32
        monkeypatch.setattr(builtins, "ptr32", lambda address: word_view(registers[address]))
        native.send_bytes(None, b"\x01\x80\xff\x00", 3)
        assert usart.sent == [0x01, 0x80, 0xFF]
        assert usart.completed_at == 0  # the pulse waits for the end of the last byte
        assert [word for word, _ in moder.log] == [OUTPUT, UART]
    finally:
        cleanup_jacdac()


def test_fallback_sends_the_bytes_then_the_pulse_mock():
    load_jacdac(native=False)
    port = importlib.import_module("jacdac_port_stm32wb")
    line = FakeLine(FakeClock())
    try:
        port.mem32[0x48000400] = UART
        line.log.clear()
        port.send_bytes(line.uart, b"abcd", 4)
        assert line.log == [
            ("write", b"abcd"),
            ("mem32", 0x48000400, OUTPUT),
            ("mem32", 0x48000400, UART),
        ]
    finally:
        cleanup_jacdac()


def test_fallback_pulse_drives_the_same_register_mock():
    load_jacdac(native=False)
    port = importlib.import_module("jacdac_port_stm32wb")
    line = FakeLine(FakeClock())
    try:
        port.mem32[0x48000400] = UART
        line.log.clear()
        port.pause(12, 0x3000)
        assert line.log == [("mem32", 0x48000400, OUTPUT), ("mem32", 0x48000400, UART)]
    finally:
        cleanup_jacdac()
