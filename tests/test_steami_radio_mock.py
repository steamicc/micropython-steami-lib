"""Mock tests of steami.Radio, the synchronous BLE radio (issue #708).

Radio runs over FakeBLE (tests/fake_machine/bluetooth.py), which refuses to
advertise and scan at once like the BLE HCI Layer stack of the board. A fake
clock drives time.ticks_ms(), time.sleep_ms(), the one-shot machine.Timer
and the end of the timed scans, one millisecond at a time.
"""

import struct
import sys
import time
import types
from pathlib import Path

import pytest

from tests.fake_machine import bluetooth as fake_bt
from tests.fake_machine import micropython_stub
from tests.fake_machine.bluetooth import SCAN_RSP, FakeBLE, frame

ROOT = Path(__file__).parent.parent

E10 = (
    "[STeaMi] Radio: the BLE radio of the STM32WB55 did not start. Install the BLE HCI "
    "Layer wireless stack: https://steamicc.github.io/steami-tools/"
    "webusb-wireless-stack/index.html (E10)"
)
E31 = (
    "[STeaMi] Radio: not enough RAM for the BLE radio. "
    "Create the Screen before the radio in the program. (E31)"
)

OTHER = bytes((0xC0, 0x01, 0x02, 0x03, 0x04, 0x05))
THIRD = bytes((0xC0, 0x01, 0x02, 0x03, 0x04, 0x06))


class Rig(object):
    """The fake clock, its one-shot timers and the radio of the test."""

    def __init__(self):
        self.now = 0
        self.timers = []
        self.ble = FakeBLE()
        self.ble.clock = lambda: self.now
        self.on_ms = None  # called after each millisecond
        self.drop = 0  # timer callbacks the scheduler drops (queue full)

    def ticks_ms(self):
        return self.now

    def advance(self, ms):
        for _ in range(ms):
            self.now += 1
            ble = self.ble
            scanning = ble.scanning
            if scanning is not None and scanning[0] and self.now - ble.scan_started >= scanning[0]:
                ble.finish_scan()
            for t in list(self.timers):
                if t.active and self.now >= t.due:
                    t.active = False
                    if self.drop:
                        self.drop -= 1
                        continue
                    t.callback(t)
            ble.pump()
            if self.on_ms is not None:
                self.on_ms()

    def armed(self):
        return [t for t in self.timers if t.active]


def make_timer(rig):
    class FakeTimer(object):
        """machine.Timer: a one-shot soft timer on the fake clock."""

        ONE_SHOT = 0
        PERIODIC = 1

        def __init__(self, timer_id=-1, mode=PERIODIC, period=-1, callback=None):
            assert timer_id == -1
            assert mode == FakeTimer.ONE_SHOT
            self.period = period
            self.due = rig.now + period
            self.callback = callback
            self.active = True
            rig.timers.append(self)

        def deinit(self):
            self.active = False

    return FakeTimer


@pytest.fixture
def rig(monkeypatch):
    """A Rig, with the steami package loaded over the fakes."""
    r = Rig()
    machine = types.ModuleType("machine")
    machine.Timer = make_timer(r)
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.setitem(sys.modules, "bluetooth", fake_bt.module(r.ble))
    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    monkeypatch.setattr(time, "ticks_ms", r.ticks_ms, raising=False)
    monkeypatch.setattr(time, "ticks_add", lambda a, b: a + b, raising=False)
    monkeypatch.setattr(time, "ticks_diff", lambda a, b: a - b, raising=False)
    monkeypatch.setattr(time, "sleep_ms", r.advance, raising=False)
    monkeypatch.syspath_prepend(str(ROOT / "lib" / "steami"))
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            monkeypatch.delitem(sys.modules, name)
    import steami
    import steami.radio

    # No jitter unless a test sets one: listening phases last 300 ms.
    monkeypatch.setattr(steami.radio, "getrandbits", lambda bits: 0)
    r.steami = steami
    r.Radio = steami.Radio
    r.lines = []
    steami.Steami.set_logger(r.lines.append)
    yield r
    for name in list(sys.modules):
        if name == "steami" or name.startswith("steami."):
            del sys.modules[name]


def advertised(ble):
    """The frame on the air, or None."""
    return None if ble.advertising is None else ble.advertising[1]


def scenario_frame(name, data):
    """trame_annonce() of the MicroPython scenarios of micropython-steami-sample."""
    nom_octets = name.encode()
    trame = bytearray(bytes((len(nom_octets) + 1, 0x09)) + nom_octets)
    trame += bytes((len(data) + 1, 0xFF)) + data
    return bytes(trame)


# --------------------------------------------------
# Start
# --------------------------------------------------


def test_mock_creating_touches_no_hardware(rig):
    radio = rig.Radio()
    assert rig.ble.active() is False
    assert rig.ble.handler is None
    assert radio.status() == rig.steami.Status.NOT_STARTED
    assert radio.devices() == []
    assert radio.rssi("STeaMi-S") is None
    assert radio.value("STeaMi-S") is None
    assert radio.received("STeaMi-S") is False
    assert rig.ble.active() is False


def test_mock_begin_activates_the_radio_once(rig):
    radio = rig.Radio()
    assert radio.begin() is True
    assert rig.ble.active() is True
    assert rig.ble.handler is not None
    assert radio.is_available()
    assert radio.error() == ""
    assert radio.chip() == "STM32WB55"
    handler = rig.ble.handler
    assert radio.begin() is True
    assert rig.ble.handler is handler
    assert rig.ble.calls == []
    assert rig.lines == []


def test_mock_begin_without_the_wireless_stack_reports_e10_once(rig):
    rig.ble.fail_active = OSError("BLE timeout")
    radio = rig.Radio()
    assert radio.begin() is False
    assert radio.status() == rig.steami.Status.NOT_RESPONDING
    assert radio.error() == "no answer"
    assert radio.chip() == ""
    assert rig.lines == [E10]
    # Every other call does nothing, without raising.
    radio.advertise("STeaMi-S", 12)
    radio.listen()
    assert radio.scan(100) == 0
    assert radio.name() == ""
    radio.set_interval(200)
    radio.stop_advertising()
    radio.end()
    assert rig.ble.calls == []
    assert radio.begin() is False
    assert rig.lines == [E10]


def test_mock_radio_that_stays_off_reports_e10(rig):
    rig.ble.inactive = True
    radio = rig.Radio()
    assert radio.begin() is False
    assert rig.lines == [E10]


def test_mock_no_memory_for_the_radio_reports_e31(rig):
    rig.ble.fail_active = MemoryError()
    radio = rig.Radio()
    assert radio.begin() is False
    assert radio.status() == rig.steami.Status.NO_MEMORY
    assert radio.error() == "no memory"
    assert rig.lines == [E31]


def test_mock_name_ends_with_the_last_two_bytes_of_the_address(rig):
    assert rig.Radio().name() == "STeaMi-37DE"
    assert rig.ble.active() is True


def test_mock_radio_is_a_lazy_public_name(rig):
    assert rig.Radio.__module__ == "steami.radio"
    assert rig.steami.__dict__["Radio"] is rig.Radio


# --------------------------------------------------
# Frames
# --------------------------------------------------


def test_mock_int16_frame_is_the_scenario_frame(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 287)
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", struct.pack("<h", 287))
    assert advertised(rig.ble) == b"\x09\x09STeaMi-S\x03\xff\x1f\x01"
    radio.advertise("STeaMi-S", -1)
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", struct.pack("<h", -1))
    radio.advertise("STeaMi-S", -32768)
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", struct.pack("<h", -32768))
    radio.advertise("STeaMi-S", 32767)
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", struct.pack("<h", 32767))


def test_mock_int8_frame_is_the_relay_frame(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-R", 1, size=1)
    assert advertised(rig.ble) == scenario_frame("STeaMi-R", struct.pack("b", 1))
    assert advertised(rig.ble) == b"\x09\x09STeaMi-R\x02\xff\x01"
    radio.advertise("STeaMi-R", -128, size=1)
    assert advertised(rig.ble) == scenario_frame("STeaMi-R", struct.pack("b", -128))


def test_mock_frame_without_value_is_the_name_alone(rig):
    radio = rig.Radio()
    radio.advertise("Beacon_M1")
    assert advertised(rig.ble) == b"\x0a\x09Beacon_M1"


def test_mock_default_name_is_name(rig):
    radio = rig.Radio()
    radio.advertise(value=2137)
    assert advertised(rig.ble) == scenario_frame("STeaMi-37DE", struct.pack("<h", 2137))


def test_mock_float_value_is_rounded(rig):
    radio = rig.Radio()
    radio.advertise("T", 2136.6)
    assert advertised(rig.ble) == scenario_frame("T", struct.pack("<h", 2137))
    radio.advertise("T", -0.6, size=1)
    assert advertised(rig.ble) == scenario_frame("T", struct.pack("b", -1))


def test_mock_text_frame_has_the_stx_marker(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-A", "hello")
    assert advertised(rig.ble) == b"\x09\x09STeaMi-A\x07\xff\x02hello"
    radio.advertise("STeaMi-A", "été")
    assert advertised(rig.ble) == scenario_frame("STeaMi-A", b"\x02" + "été".encode())


def test_mock_short_text_is_padded_to_three_bytes(rig):
    # One and two bytes are the integer frames: a text never has that length.
    radio = rig.Radio()
    radio.advertise("A", "")
    assert advertised(rig.ble) == b"\x02\x09A\x04\xff\x02\x00\x00"
    radio.advertise("A", "x")
    assert advertised(rig.ble) == b"\x02\x09A\x04\xff\x02x\x00"
    radio.advertise("A", "xy")
    assert advertised(rig.ble) == b"\x02\x09A\x04\xff\x02xy"


def test_mock_longest_text_fills_31_bytes(rig):
    radio = rig.Radio()
    name = radio.name()
    assert len(name) == 11
    radio.advertise(name, "x" * 15)  # 26 - 11
    assert len(advertised(rig.ble)) == 31
    with pytest.raises(ValueError, match="32 bytes"):
        radio.advertise(name, "x" * 16)
    with pytest.raises(ValueError, match="32 bytes"):
        radio.advertise(name, "é" * 8)  # 16 bytes of UTF-8


def test_mock_too_long_name_raises_value_error(rig):
    radio = rig.Radio()
    radio.advertise("n" * 25, 1)
    assert len(advertised(rig.ble)) == 31
    with pytest.raises(ValueError):
        radio.advertise("n" * 26, 1)
    radio.advertise("n" * 29)
    with pytest.raises(ValueError):
        radio.advertise("n" * 30)


@pytest.mark.parametrize(
    ("value", "size"), [(32768, 2), (-32769, 2), (128, 1), (-129, 1), (1, 3), (1, 0)]
)
def test_mock_value_out_of_range_raises_value_error(rig, value, size):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.advertise("A", value, size=size)
    assert advertised(rig.ble) is None


# --------------------------------------------------
# Advertising alone
# --------------------------------------------------


def test_mock_advertising_alone_is_continuous_and_non_connectable(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 5)
    assert rig.ble.advertising == (100000, scenario_frame("STeaMi-S", b"\x05\x00"), False)
    assert rig.armed() == []
    rig.advance(5000)
    assert rig.ble.scanning is None
    assert len(rig.ble.calls) == 1


def test_mock_same_frame_does_not_restart_the_advertisement(rig):
    radio = rig.Radio()
    radio.advertise("STeaMi-S", 5)
    radio.advertise("STeaMi-S", 5)
    assert len(rig.ble.calls) == 1
    radio.advertise("STeaMi-S", 6)
    assert len(rig.ble.calls) == 2
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", b"\x06\x00")


def test_mock_set_interval_changes_the_running_advertisement(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.set_interval(1000)
    assert rig.ble.advertising[0] == 1000000
    radio.set_interval(100)
    assert rig.ble.advertising[0] == 100000
    with pytest.raises(ValueError):
        radio.set_interval(19)


def test_mock_set_interval_before_advertising(rig):
    radio = rig.Radio()
    radio.set_interval(250)
    assert rig.ble.calls == []
    radio.advertise("A", 1)
    assert rig.ble.advertising[0] == 250000


def test_mock_stop_advertising(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.stop_advertising()
    assert rig.ble.advertising is None
    radio.stop_advertising()
    rig.advance(1000)
    assert rig.ble.scanning is None


# --------------------------------------------------
# Listening alone
# --------------------------------------------------


def test_mock_listening_alone_chains_active_scans(rig):
    radio = rig.Radio()
    radio.listen()
    assert rig.ble.scanning == (300, 30000, 30000, True)
    rig.advance(300)
    assert rig.ble.scanning == (300, 30000, 30000, True)
    assert rig.ble.calls == [("scan", 300), ("scan", 300)]
    rig.advance(3000)
    assert rig.ble.advertising is None
    assert rig.ble.refused == []


def test_mock_listen_false_stops_at_the_end_of_the_scan(rig):
    radio = rig.Radio()
    radio.listen()
    rig.advance(100)
    radio.listen(False)
    assert rig.ble.scanning is not None
    rig.advance(200)
    assert rig.ble.scanning is None
    rig.advance(1000)
    assert rig.ble.calls == [("scan", 300)]


def test_mock_listening_phase_gets_a_random_jitter(rig, monkeypatch):
    monkeypatch.setattr(rig.steami.radio, "getrandbits", lambda bits: (1 << bits) - 1)
    radio = rig.Radio()
    radio.listen()
    assert rig.ble.scanning[0] == 300 + 127


# --------------------------------------------------
# Alternation
# --------------------------------------------------


def test_mock_alternates_advertising_and_listening(rig):
    radio = rig.Radio()
    radio.listen()
    radio.advertise("STeaMi-S", 7)
    # The running scan ends first: the stack refuses to advertise during a scan.
    assert rig.ble.advertising is None
    rig.advance(300)
    assert advertised(rig.ble) == scenario_frame("STeaMi-S", b"\x07\x00")
    rig.advance(299)
    assert rig.ble.advertising is not None
    rig.advance(1)
    assert rig.ble.advertising is None
    assert rig.ble.scanning == (300, 30000, 30000, True)
    rig.advance(300)
    assert rig.ble.advertising is not None
    for _ in range(20):
        rig.advance(600)
    assert rig.ble.refused == []
    starts = [c for c in rig.ble.calls if c[0] == "advertise" and c[1] is not None]
    assert len(starts) == 22


def test_mock_alternation_in_sync_event_mode(rig):
    rig.ble.sync = True
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    for _ in range(10):
        rig.advance(600)
    assert rig.ble.refused == []
    assert radio.scan(200) == 0
    rig.advance(1200)
    assert rig.ble.refused == []


def test_mock_advertising_phase_lasts_at_least_the_interval(rig):
    radio = rig.Radio()
    radio.set_interval(1000)
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(999)
    assert rig.ble.advertising is not None
    rig.advance(1)
    assert rig.ble.scanning is not None


def test_mock_new_value_during_a_scan_waits_for_the_next_advertising_phase(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(300)
    assert rig.ble.scanning is not None
    calls = len(rig.ble.calls)
    radio.advertise("A", 2)
    assert len(rig.ble.calls) == calls
    rig.advance(300)
    assert advertised(rig.ble) == scenario_frame("A", b"\x02\x00")
    assert rig.ble.refused == []


def test_mock_new_value_during_advertising_phase_is_sent_at_once(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(100)
    radio.advertise("A", 2)
    assert advertised(rig.ble) == scenario_frame("A", b"\x02\x00")
    # The phase keeps its length.
    rig.advance(200)
    assert rig.ble.scanning is not None


def test_mock_stop_advertising_during_alternation_keeps_listening(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(100)
    radio.stop_advertising()
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None
    for _ in range(5):
        rig.advance(300)
        assert rig.ble.scanning is not None
    assert rig.ble.refused == []


def test_mock_listen_false_during_alternation_goes_back_to_continuous_advertising(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(100)
    radio.listen(False)
    rig.advance(5000)
    assert rig.ble.advertising is not None
    assert rig.ble.scanning is None
    radio.listen()
    radio.listen(False)
    radio.listen()
    rig.advance(300)
    assert rig.ble.scanning is not None


def test_mock_listen_while_advertising_starts_the_alternation(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    rig.advance(1000)
    radio.listen()
    assert rig.ble.advertising is not None
    rig.advance(300)
    assert rig.ble.scanning is not None
    assert rig.ble.refused == []


def test_mock_late_callback_of_a_cancelled_timer_is_ignored(rig):
    # A soft timer callback already queued runs even after deinit().
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    stale = rig.armed()[0]
    radio.listen(False)
    rig.advance(100)
    radio.listen()
    stale.callback(stale)
    assert rig.ble.advertising is not None
    rig.advance(299)
    assert rig.ble.advertising is not None
    rig.advance(1)
    assert rig.ble.scanning is not None


def test_mock_refused_start_is_tried_again(rig):
    radio = rig.Radio()
    rig.ble.fail_next = OSError(-5)
    radio.advertise("A", 1)
    assert rig.ble.advertising is None
    rig.advance(50)
    assert rig.ble.advertising is not None
    radio.listen()
    rig.advance(300)
    rig.ble.fail_next = OSError(-5)
    rig.advance(300)  # the scan ends; the next advertisement fails, then works
    rig.advance(50)
    assert rig.ble.advertising is not None


# --------------------------------------------------
# Reception
# --------------------------------------------------


def listening(rig):
    radio = rig.Radio()
    radio.listen()
    return radio


def test_mock_received_value_and_rssi(rig):
    radio = listening(rig)
    assert rig.ble.hear(OTHER, -60, scenario_frame("STeaMi-S", struct.pack("<h", 287)))
    assert radio.value("STeaMi-S") == 287
    assert radio.rssi("STeaMi-S") == -60
    assert radio.received("STeaMi-S") is True
    assert radio.received("STeaMi-S") is False
    assert radio.received("STeaMi-R") is False
    rig.ble.hear(OTHER, -61, scenario_frame("STeaMi-S", struct.pack("<h", -1)))
    assert radio.received("STeaMi-S") is True
    assert radio.value("STeaMi-S") == -1


def test_mock_received_int8_and_text_values(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, scenario_frame("STeaMi-R", struct.pack("b", -5)))
    assert radio.value("STeaMi-R") == -5
    rig.ble.hear(THIRD, -60, scenario_frame("STeaMi-A", b"\x02" + "été".encode()))
    assert radio.value("STeaMi-A") == "été"
    rig.ble.hear(THIRD, -60, scenario_frame("STeaMi-A", b"\x02x\x00"))
    assert radio.value("STeaMi-A") == "x"
    rig.ble.hear(THIRD, -60, scenario_frame("STeaMi-A", b"\x02\x00\x00"))
    assert radio.value("STeaMi-A") == ""


def test_mock_text_sent_is_the_text_received(rig):
    sender = rig.Radio()
    sender.advertise("STeaMi-A", "bonjour")
    sent = advertised(rig.ble)
    sender.stop_advertising()
    receiver = listening(rig)
    rig.ble.hear(OTHER, -50, sent)
    assert receiver.value("STeaMi-A") == "bonjour"


@pytest.mark.parametrize(
    "data",
    [
        b"\xff\xff\x59\x08",  # ble-beacon: company 0xFFFF, then an int16
        b"\x4c\x00\x10\x05",  # a phone: Apple company ID
        b"\x02\xff\xfe",  # the text marker with bytes that are not UTF-8
        b"",
    ],
)
def test_mock_other_manufacturer_data_reads_none(rig, data):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, scenario_frame("X", data))
    assert radio.value("X") is None
    assert radio.rssi("X") == -60


def test_mock_first_manufacturer_data_counts(rig):
    # As extract_manufacturer_data() of the scenarios and their Arduino sketches.
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("X", b"\x07") + bytes((2, 0xFF, 0x09)))
    assert radio.value("X") == 7


def test_mock_frame_without_manufacturer_data_reads_none(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("Beacon_M1", flags=True))
    assert radio.value("Beacon_M1") is None
    assert radio.rssi("Beacon_M1") == -60
    assert radio.received("Beacon_M1")


def test_mock_reception_copies_the_buffers_of_the_stack(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, scenario_frame("STeaMi-S", b"\x01\x02"))
    assert radio.devices() == ["STeaMi-S"]
    assert radio.value("STeaMi-S") == 0x0201
    assert radio.value("c0:01:02:03:04:05") == 0x0201


def test_mock_devices_strongest_first_with_prefix(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -80, frame("STeaMi-1234", b"\x01\x00"))
    rig.ble.hear(THIRD, -40, frame("STeaMi-ABCD", b"\x02\x00"))
    rig.ble.hear(b"\x11" * 6, -60, frame(None, b"\x4c\x00"))
    rig.ble.hear(b"\x22" * 6, -50, frame("Phone"))
    assert radio.devices() == ["STeaMi-ABCD", "Phone", "11:11:11:11:11:11", "STeaMi-1234"]
    assert radio.devices("STeaMi") == ["STeaMi-ABCD", "STeaMi-1234"]
    assert radio.devices("Nothing") == []
    assert radio.rssi("11:11:11:11:11:11") == -60


def test_mock_own_frames_are_not_listed(rig):
    radio = listening(rig)
    rig.ble.hear(rig.ble.mac, -20, frame("STeaMi-37DE", b"\x01\x00"))
    assert radio.devices() == []
    assert radio.received("STeaMi-37DE") is False


def test_mock_scan_response_completes_the_name_and_keeps_the_value(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -70, frame(None, b"\x05\x00"), adv_type=0)
    assert radio.devices() == ["c0:01:02:03:04:05"]
    rig.ble.hear(OTHER, -71, frame("Sensor"), adv_type=SCAN_RSP)
    assert radio.devices() == ["Sensor"]
    assert radio.value("Sensor") == 5
    assert radio.rssi("Sensor") == -71
    # A new advertisement without the value clears it; the name stays.
    rig.ble.hear(OTHER, -72, frame(None), adv_type=0)
    assert radio.value("Sensor") is None


def test_mock_two_boards_with_one_name_read_the_last_heard(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -70, frame("STeaMi-S", b"\x01\x00"))
    rig.advance(1)
    rig.ble.hear(THIRD, -50, frame("STeaMi-S", b"\x02\x00"))
    assert radio.value("STeaMi-S") == 2
    assert radio.rssi("STeaMi-S") == -50
    assert radio.received("STeaMi-S") is True
    assert radio.received("STeaMi-S") is False


def test_mock_silent_board_ages_out(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("STeaMi-S", b"\x01\x00"))
    rig.advance(3000)
    assert radio.rssi("STeaMi-S") == -60
    assert radio.value("STeaMi-S") == 1
    assert radio.devices() == ["STeaMi-S"]
    rig.advance(1)
    assert radio.rssi("STeaMi-S") is None
    assert radio.value("STeaMi-S") is None
    assert radio.devices() == []
    radio.set_max_age(10000)
    assert radio.rssi("STeaMi-S") == -60


def test_mock_table_keeps_16_devices_dropping_unnamed_ones_first(rig):
    radio = listening(rig)
    rig.ble.hear(b"\x00" * 6, -60, frame("STeaMi-old", b"\x01\x00"))
    rig.advance(1)
    for i in range(1, 15):
        rig.ble.hear(bytes((i,)) * 6, -60, frame("N{}".format(i)))
        rig.advance(1)
    rig.ble.hear(b"\x0f" * 6, -60, frame(None))  # the only unnamed one
    rig.advance(1)
    assert len(radio.devices()) == 16
    rig.ble.hear(b"\x10" * 6, -60, frame("New"))
    names = radio.devices()
    assert len(names) == 16
    assert "0f:0f:0f:0f:0f:0f" not in names
    assert "STeaMi-old" in names
    rig.advance(1)
    rig.ble.hear(b"\x11" * 6, -60, frame("Newer"))
    names = radio.devices()
    assert "STeaMi-old" not in names
    assert "Newer" in names


# --------------------------------------------------
# Blocking scan
# --------------------------------------------------


def test_mock_scan_blocks_for_the_duration_and_counts(rig):
    radio = rig.Radio()
    heard = []

    def air():
        if rig.now == 1000:
            heard.append(rig.ble.hear(OTHER, -60, frame("STeaMi-1", b"\x01\x00")))
        if rig.now == 4000:
            heard.append(rig.ble.hear(THIRD, -50, frame(None)))

    rig.on_ms = air
    assert radio.scan(5000) == 2
    assert heard == [True, True]
    assert 5000 <= rig.now < 5100
    assert rig.ble.scanning is None
    # Heard during the scan: fresh at its end, even after max_age.
    assert radio.devices() == ["c0:01:02:03:04:06", "STeaMi-1"]
    rig.on_ms = None
    rig.advance(3000)
    assert radio.devices() == ["c0:01:02:03:04:06", "STeaMi-1"]


def test_mock_scan_empties_the_table_first(rig):
    radio = listening(rig)
    rig.ble.hear(OTHER, -60, frame("Old"))
    assert radio.scan(100) == 0
    assert radio.devices() == []


def test_mock_scan_during_alternation_then_resumes(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(100)  # advertising phase
    assert radio.scan(200) == 0
    assert rig.ble.refused == []
    assert rig.ble.advertising is not None  # resumed
    rig.advance(300)
    assert rig.ble.scanning is not None  # the alternation goes on
    rig.advance(100)  # listening phase
    assert radio.scan(200) == 0
    assert rig.ble.refused == []
    assert rig.ble.calls.count(("scan", None)) == 1
    rig.advance(3000)
    assert rig.ble.refused == []


def test_mock_scan_returns_when_the_stack_never_says_done(rig):
    radio = rig.Radio()
    radio.begin()
    original = rig.ble.finish_scan

    def lost():
        rig.ble.scanning = None  # no _IRQ_SCAN_DONE

    rig.ble.finish_scan = lost
    assert radio.scan(100) == 0
    assert rig.now < 1000
    rig.ble.finish_scan = original
    radio.listen()
    assert rig.ble.scanning is not None


def test_mock_scan_after_stop_leaves_the_radio_quiet(rig):
    radio = rig.Radio()
    assert radio.scan(100) == 0
    rig.advance(1000)
    assert rig.ble.scanning is None
    assert rig.ble.advertising is None


# --------------------------------------------------
# End
# --------------------------------------------------


def test_mock_end_stops_everything_and_frees_the_irq(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(400)
    rig.ble.hear(OTHER, -60, frame("B"))
    radio.end()
    assert rig.ble.advertising is None
    assert rig.ble.scanning is None
    assert rig.ble.handler is None
    assert radio.status() == rig.steami.Status.NOT_STARTED
    assert radio.devices() == []
    rig.advance(2000)
    assert rig.ble.advertising is None
    assert rig.ble.scanning is None
    radio.listen()
    assert rig.ble.scanning is not None
    assert rig.ble.handler is not None
    assert rig.ble.refused == []


def test_mock_end_before_begin_does_nothing(rig):
    rig.Radio().end()
    assert rig.ble.calls == []
    assert rig.ble.active() is False


# --------------------------------------------------
# Interleaving, dropped callbacks, bad arguments (review of issue #708)
# --------------------------------------------------


def expire_before(rig, obj, name):
    """Run the pending timer callback just before the first call of obj.name()."""
    original = getattr(obj, name)

    def wrapper(*args, **kwargs):
        setattr(obj, name, original)
        t = rig.armed()[0]
        t.active = False
        t.callback(t)
        return original(*args, **kwargs)

    setattr(obj, name, wrapper)


def test_mock_expire_between_check_and_send_of_advertise_keeps_the_scan_phase(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    expire_before(rig, rig.ble, "gap_advertise")
    radio.advertise("A", 2)  # the stack refuses: _expire started a scan meanwhile
    assert rig.ble.scanning is not None
    assert radio._phase == 2
    rig.advance(300)  # its _IRQ_SCAN_DONE is handled: advertising at once
    assert advertised(rig.ble) == scenario_frame("A", b"\x02\x00")


def test_mock_expire_between_check_and_cancel_of_stop_advertising_keeps_the_scan_phase(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    expire_before(rig, radio, "_timer_cancel")
    radio.stop_advertising()
    assert rig.ble.scanning is not None
    assert radio._phase == 2
    rig.advance(300)
    assert rig.ble.scanning is not None  # listening goes on


@pytest.mark.parametrize("call", ["advertise", "received", "devices", "value"])
def test_mock_dropped_timer_callback_is_kicked_by_the_program(rig, call):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.drop = 1
    rig.advance(450)  # due at 300: the callback was dropped
    assert rig.ble.advertising is not None
    assert rig.ble.scanning is None
    if call == "advertise":
        radio.advertise("A", 1)
    else:
        getattr(radio, call)(*(() if call == "devices" else ("A",)))
    assert rig.ble.advertising is None
    assert rig.ble.scanning is not None


def test_mock_late_timer_that_is_not_lost_is_left_alone(rig):
    radio = rig.Radio()
    radio.advertise("A", 1)
    radio.listen()
    rig.advance(250)
    radio.devices()
    assert rig.ble.advertising is not None


@pytest.mark.parametrize("ms", [0, -5])
def test_mock_scan_of_no_duration_raises_value_error(rig, ms):
    radio = rig.Radio()
    with pytest.raises(ValueError):
        radio.scan(ms)
    assert rig.ble.calls == []


@pytest.mark.parametrize("call", ["devices", "received", "value"])
def test_mock_reads_walk_a_snapshot_of_the_table(rig, monkeypatch, call):
    radio = listening(rig)
    for addr in (OTHER, THIRD):
        rig.ble.hear(addr, -50, frame("B", b"\x01"))

    def change(*args):
        radio._table[b"\x00" * 6] = [None, -1, None, rig.now, True]
        return 0

    # The table changes while a read walks it, as a scheduled callback would.
    monkeypatch.setattr(rig.steami.radio, "ticks_diff" if call == "devices" else "_hex", change)
    getattr(radio, call)(*(() if call == "devices" else ("Z",)))
