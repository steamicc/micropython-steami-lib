"""The command core of the Jacdac module emulator (tests/jacdac_emulator/emulator_core.py)."""

import json
import struct

import pytest

from tests.fake_machine import jacdac_line  # noqa: F401  (puts the emulator on sys.path)

from emulator_core import NOTHING, Emulator, LineReader  # isort: skip  # noqa: E402

KEYCAP1 = "ee01" + "0000000000" + "01"
KEYCAP2 = "ee01" + "0000000000" + "02"


def run(emu, line, now=0):
    answer = emu.execute(line, now)
    assert answer.startswith("OK "), answer
    return json.loads(answer[3:])


def plug(emu, kind, now=0):
    return run(emu, "plug " + kind, now)["id"]


def other(packets):
    """The packets that are not announces."""
    return [p for p in packets if p[1:3] != (0, 0)]


def codes(packets):
    return [(p[1], p[2]) for p in packets]


def test_hello():
    assert Emulator().execute("hello", 0) == 'OK {"protocol": 6, "impl": "micropython"}'
    assert json.loads(Emulator(impl="arduino").execute("hello", 0)[3:])["impl"] == "arduino"


def test_line_reader_assembles_pieces_and_strips_cr():
    reader = LineReader()
    assert reader.feed("pl") == []
    assert reader.feed("ug keycap\r\n") == ["plug keycap"]
    assert reader.feed("a\nb\nc") == ["a", "b"]
    assert reader.feed("\n") == ["c"]


def test_malformed_commands_answer_err():
    emu = Emulator()
    ident = plug(emu, "keycap")
    for line in ("plug lamp", "press zz", "turn %s x" % ident, "", "nonsense", "level " + ident):
        assert emu.execute(line, 0).startswith("ERR "), line


def test_plug_default_ids_and_reset_restart_the_order():
    emu = Emulator()
    assert plug(emu, "keycap") == KEYCAP1
    assert plug(emu, "keycap") == KEYCAP2
    assert run(emu, "reset") == {}
    assert plug(emu, "keycap") == KEYCAP1
    assert len(bytes.fromhex(KEYCAP1)) == 8


def test_plug_explicit_id_and_duplicates():
    emu = Emulator()
    assert run(emu, "plug keycap 0102030405060708") == {"id": "0102030405060708"}
    assert emu.execute("plug keycap 0102030405060708", 0).startswith("ERR ")
    assert emu.execute("plug keycap 0102", 0).startswith("ERR ")


def test_announces_at_plug_time_and_every_523_ms():
    emu = Emulator()
    ident = plug(emu, "keycap", now=100)
    seen = []
    for t in range(100, 1700):
        seen.extend((t, packet) for packet in emu.due(t))
    assert [t for t, _ in seen] == [100, 623, 1146, 1669]
    device, index, command, payload = seen[0][1]
    assert (device, index, command) == (bytes.fromhex(ident), 0, 0x0000)
    assert [p[3][0] & 0x0F for _, p in seen] == [1, 2, 3, 4]
    assert struct.unpack("<I", payload[4:8]) == (0x1473A263,)


def test_each_module_announces_from_its_own_plug_time():
    emu = Emulator()
    plug(emu, "keycap", now=0)
    plug(emu, "slider", now=200)
    times = []
    for t in range(800):
        times += [t] * len(emu.due(t))
    assert times == [0, 200, 523, 723]


def test_unplug_stops_announcing_and_replug_resumes_at_once():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "unplug " + ident, 100)
    assert not emu.due(600)
    assert emu.receive(0x01, bytes.fromhex(ident), [(1, 0x1101, b"")], 0, 650) is None
    assert not emu.due(650)
    run(emu, "replug " + ident, 700)
    packets = emu.due(700)
    assert len(packets) == 1 and packets[0][2] == 0x0000
    assert packets[0][3][0] & 0x0F == 2  # the counter continues, no restart


def test_get_is_answered_after_receive():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.receive(0x01, bytes.fromhex(ident), [(1, 0x1101, b"")], 0, 10)
    assert emu.due(10) == [(bytes.fromhex(ident), 1, 0x1101, b"\x00\x00")]
    assert not emu.due(11)


def test_set_is_acked_and_listed_by_state():
    emu = Emulator()
    ident = plug(emu, "ring")
    emu.receive(0x03, bytes.fromhex(ident), [(1, 0x2001, b"\x10\x00")], 0xBEEF, 5)
    assert other(emu.due(5)) == [(bytes.fromhex(ident), 0x3F, 0xBEEF, b"")]
    state = run(emu, "state " + ident)
    assert state["writes"] == [[1, 1, "1000"]]
    assert state["registers"]["1:001"] == "1000"
    assert state["registers"]["1:002"] == "00" * 24
    assert state["kind"] == "ring" and state["plugged"] is True
    assert state["commands"] == [] and state["dropped"] == 0
    assert run(emu, "state " + ident)["writes"] == []  # emptied by each state


def test_state_gets_and_commands_and_caps():
    emu = Emulator()
    ident = plug(emu, "ring")
    device = bytes.fromhex(ident)
    emu.receive(0x01, device, [(1, 0x1001, b""), (1, 0x1001, b"")], 0, 0)
    emu.receive(0x01, device, [(0, 0x0081, b"")], 0, 0)
    for n in range(40):
        emu.receive(0x01, device, [(1, 0x2001, bytes([n, 0]))], 0, 0)
    state = run(emu, "state " + ident)
    assert state["gets"] == 2
    assert state["commands"] == [[0, 0x81, ""]]
    assert len(state["writes"]) == 32
    assert state["writes"][0] == [1, 1, "0800"]
    assert state["writes"][-1] == [1, 1, "2700"]
    assert state["dropped"] == 8
    assert run(emu, "state " + ident)["dropped"] == 0


def test_commands_cap_at_32():
    emu = Emulator()
    ident = plug(emu, "keycap")
    for n in range(35):
        emu.receive(0x01, bytes.fromhex(ident), [(0, 0x0081, bytes([n]))], 0, 0)
    state = run(emu, "state " + ident)
    assert len(state["commands"]) == 32 and state["dropped"] == 3
    assert state["commands"][0] == [0, 0x81, "03"]


def test_press_and_release_set_pressure_and_send_event_copies():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "press " + ident, 1000)
    got = []
    for t in range(1000, 1200, 5):
        got += [(t, p) for p in other(emu.due(t))]
    assert [t for t, _ in got] == [1000, 1020, 1120]
    assert {p[1:] for _, p in got} == {(1, 0x8101, b"")}
    assert run(emu, "state " + ident)["registers"]["1:101"] == "ffff"
    run(emu, "release " + ident, 2000)
    got = [p for t in range(2000, 2200, 5) for p in other(emu.due(t))]
    assert len(got) == 3
    assert {p[1:] for p in got} == {(1, 0x8202, struct.pack("<I", 1000))}  # how long it was down
    assert run(emu, "state " + ident)["registers"]["1:101"] == "0000"


def button_events(emu, start, stop):
    """(time, service index, code, payload, counter) of each event copy sent."""
    got = []
    for t in range(start, stop):
        for _, index, command, payload in other(emu.due(t)):
            got.append((t, index, command & 0xFF, payload, command >> 8 & 0x7F))
    return got


@pytest.mark.parametrize(("kind", "index"), [("keycap", 1), ("rotary", 2)])
def test_held_button_sends_a_hold_every_500_ms(kind, index):
    emu = Emulator()
    ident = plug(emu, kind)
    emu.due(0)
    run(emu, "press " + ident, 1000)
    got = button_events(emu, 1000, 2200)
    run(emu, "release " + ident, 2200)
    got += button_events(emu, 2200, 4000)
    assert {event[1] for event in got} == {index}
    assert [event[0] for event in got if event[2] == 0x81] == [1500, 1520, 1620, 2000, 2020, 2120]
    # Each event has its own counter, shared by its copies; no hold after the release.
    assert [event[2:] for event in got[::3]] == [
        (0x01, b"", 1),
        (0x81, bytes.fromhex("f4010000"), 2),
        (0x81, bytes.fromhex("e8030000"), 3),
        (0x02, struct.pack("<I", 1200), 4),
    ]
    # Each copy of a hold gives the time at which it leaves, as the kit's Rotary Button.
    held = [struct.unpack("<I", event[3])[0] for event in got if event[2] == 0x81]
    assert held == [500, 520, 620, 1000, 1020, 1120]


def test_a_new_event_drops_the_last_copy_of_the_one_before():
    emu = Emulator()
    ident = plug(emu, "rotary")
    twin = plug(emu, "rotary")
    emu.due(0)
    run(emu, "press " + twin, 1000)
    run(emu, "press " + ident, 1000)
    got = [(t, p) for t in range(1000, 1100) for p in other(emu.due(t))]
    run(emu, "release " + ident, 1100)
    got += [(t, p) for t in range(1100, 1400) for p in other(emu.due(t))]
    sent = {i: [(t, p[2] & 0xFF) for t, p in got if p[0].hex() == i] for i in (ident, twin)}
    assert sent[ident] == [(1000, 1), (1020, 1), (1100, 2), (1120, 2), (1220, 2)]
    assert sent[twin] == [(1000, 1), (1020, 1), (1120, 1)]  # another module: not concerned


def test_two_events_at_once_are_both_sent():
    emu = Emulator()
    ident = plug(emu, "magnet")
    emu.due(0)
    run(emu, "magnet %s in" % ident, 1000)
    run(emu, "magnet %s out" % ident, 1000)
    got = [(event[0], event[2]) for event in button_events(emu, 1000, 1400)]
    assert got == [(1000, 1), (1000, 2), (1020, 1), (1020, 2), (1120, 2)]


def test_click_is_too_short_for_a_hold_and_gives_its_duration():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "click " + ident, 1000)
    got = button_events(emu, 1000, 3000)
    assert [event[2:4] for event in got[::3]] == [(0x01, b""), (0x02, struct.pack("<I", 50))]


def subscribe(emu, ident, index, samples, now):
    emu.receive(0x03, bytes.fromhex(ident), [(index, 0x2003, bytes([samples]))], 0xBEEF, now)


def reports(emu, start, stop):
    """(time, service index, payload) of each reading sent by itself."""
    got = []
    for t in range(start, stop):
        got += [(t, p[1], p[3]) for p in emu.due(t) if p[2] == 0x1101]
    return got


def test_streaming_sends_the_asked_samples_every_102_ms_then_stops():
    emu = Emulator()
    ident = plug(emu, "slider")
    run(emu, "level %s 50" % ident)
    emu.due(0)
    subscribe(emu, ident, 1, 3, 1000)
    assert reports(emu, 1000, 1200) == [(1102, 1, b"\x00\x80")]
    assert run(emu, "state " + ident)["registers"]["1:003"] == "02"  # the samples left
    run(emu, "level %s 100" % ident)  # the current value is sent
    assert reports(emu, 1200, 3000) == [(1204, 1, b"\x00\xff"), (1306, 1, b"\x00\xff")]
    assert run(emu, "state " + ident)["registers"]["1:003"] == "00"


def test_streaming_runs_per_service_and_zero_stops_it():
    emu = Emulator()
    ident = plug(emu, "rotary")
    emu.due(0)
    subscribe(emu, ident, 1, 255, 1000)
    subscribe(emu, ident, 2, 255, 1050)
    got = reports(emu, 1000, 1250)
    assert got == [(1102, 1, bytes(4)), (1152, 2, bytes(2)), (1204, 1, bytes(4))]
    subscribe(emu, ident, 1, 0, 1250)
    assert [event[1] for event in reports(emu, 1250, 1500)] == [2, 2, 2]


def test_a_restart_or_an_unplugged_module_sends_no_reading():
    emu = Emulator()
    ident = plug(emu, "slider")
    emu.due(0)
    emu.due(523)
    subscribe(emu, ident, 1, 255, 600)
    run(emu, "unplug " + ident, 650)
    assert reports(emu, 650, 900) == []
    run(emu, "replug " + ident, 900)
    assert reports(emu, 900, 1100) != []
    run(emu, "restart " + ident, 1100)
    assert reports(emu, 1100, 2000) == []
    assert run(emu, "state " + ident)["registers"]["1:003"] == "00"


def test_ring_acks_a_streaming_request_and_sends_nothing():
    emu = Emulator()
    ident = plug(emu, "ring")
    emu.due(0)
    subscribe(emu, ident, 1, 255, 10)
    assert emu.due(10) == [(bytes.fromhex(ident), 0x3F, 0xBEEF, b"")]
    assert reports(emu, 11, 500) == []
    assert "1:003" not in run(emu, "state " + ident)["registers"]


def test_two_held_buttons_keep_their_own_time():
    emu = Emulator()
    first, second = plug(emu, "keycap"), plug(emu, "keycap")
    emu.due(0)
    run(emu, "press " + first, 1000)
    run(emu, "press " + second, 1200)
    button_events(emu, 1000, 1300)  # the downs
    got = button_events(emu, 1300, 1800)
    assert [event[0] for event in got if event[2] == 0x81] == [1500, 1520, 1620, 1700, 1720]
    run(emu, "release " + first, 1800)
    got = button_events(emu, 1800, 2400)
    assert [event[0] for event in got if event[2] == 0x81] == [1820, 2200, 2220, 2320]


def test_release_without_a_press_has_a_zero_duration():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "release " + ident, 1000)
    assert button_events(emu, 1000, 1001) == [(1000, 1, 0x02, bytes(4), 1)]


def test_restart_and_reset_end_a_hold():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.due(523)
    run(emu, "press " + ident, 600)
    button_events(emu, 600, 700)
    run(emu, "restart " + ident, 700)
    assert button_events(emu, 700, 2000) == []
    run(emu, "press " + ident, 2000)
    run(emu, "reset", 2001)
    assert all(emu.due(t) is NOTHING for t in range(2001, 3000))


def test_event_counter_wraps_after_127():
    emu = Emulator()
    ident = plug(emu, "magnet")  # no hold events between two gestures
    for n in range(128):
        run(emu, "magnet %s in" % ident, n * 1000)
        packets = emu.due(n * 1000 + 100)
        assert packets
    assert (packets[-1][2] >> 8) & 0x7F == 1


def test_click_timing_down_0_20_up_50_70_170():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "click " + ident, 1000)
    got = []
    for t in range(1000, 1300, 1):
        got += [(t - 1000, p[2] & 0xFF) for p in other(emu.due(t))]
    assert got == [(0, 1), (20, 1), (50, 2), (70, 2), (170, 2)]


def test_click_n_repeats_every_100_ms():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "click %s 3" % ident, 1000)
    got = []
    for t in range(1000, 1500, 1):
        got += [(t - 1000, p[2] & 0xFF) for p in other(emu.due(t))]
    downs = [t for t, code in got if code == 1]
    ups = [t for t, code in got if code == 2]
    assert downs == [0, 20, 100, 120, 200, 220]
    assert ups == [50, 70, 150, 170, 250, 270, 370]


def test_rotary_button_is_service_2():
    emu = Emulator()
    ident = plug(emu, "rotary")
    emu.due(0)
    run(emu, "press " + ident, 10)
    packets = emu.due(10)
    assert packets[0][1:] == (2, 0x8101, b"")
    assert run(emu, "state " + ident)["registers"]["2:101"] == "ffff"
    run(emu, "click " + ident, 100)  # works on the rotary too


def test_press_on_other_kinds_is_an_error():
    emu = Emulator()
    ident = plug(emu, "slider")
    assert emu.execute("press " + ident, 0).startswith("ERR ")
    assert emu.execute("click " + ident, 0).startswith("ERR ")


def test_turn_adds_signed_clicks():
    emu = Emulator()
    ident = plug(emu, "rotary")
    assert run(emu, "turn %s 5" % ident) == {"position": 5}
    assert run(emu, "turn %s -8" % ident) == {"position": -3}
    registers = run(emu, "state " + ident)["registers"]
    assert registers["1:101"] == struct.pack("<i", -3).hex()
    assert emu.due(0)[0][2] == 0x0000  # no event, only the announce
    assert not emu.due(10)
    assert emu.execute("turn %s 1" % plug(emu, "keycap"), 0).startswith("ERR ")


def test_level_conversions():
    emu = Emulator()
    light = plug(emu, "light")
    slider = plug(emu, "slider")
    magnet = plug(emu, "magnet")
    run(emu, "level %s 50" % light)
    assert run(emu, "state " + light)["registers"]["1:101"] == struct.pack("<H", 32768).hex()
    run(emu, "level %s 100" % light)
    assert run(emu, "state " + light)["registers"]["1:101"] == "ffff"
    run(emu, "level %s 50" % slider)
    assert (
        run(emu, "state " + slider)["registers"]["1:101"] == "0080"
    )  # high byte 128 (127.5 rounds even)
    run(emu, "level %s 100" % slider)
    assert run(emu, "state " + slider)["registers"]["1:101"] == "00ff"
    run(emu, "level %s 50" % magnet)
    assert run(emu, "state " + magnet)["registers"]["1:101"] == struct.pack("<h", 16384).hex()
    run(emu, "level %s -100" % magnet)
    assert run(emu, "state " + magnet)["registers"]["1:101"] == struct.pack("<h", -32767).hex()


def test_level_rejects_bad_values_and_kinds():
    emu = Emulator()
    light = plug(emu, "light")
    assert emu.execute("level %s 101" % light, 0).startswith("ERR ")
    assert emu.execute("level %s -1" % light, 0).startswith("ERR ")
    assert emu.execute("level %s abc" % light, 0).startswith("ERR ")
    assert emu.execute("level %s 5" % plug(emu, "keycap"), 0).startswith("ERR ")


def test_magnet_in_out():
    emu = Emulator()
    ident = plug(emu, "magnet")
    emu.due(0)
    run(emu, "magnet %s in" % ident, 100)
    packets = emu.due(100)
    assert packets[0][1:] == (1, 0x8101, b"")
    assert run(emu, "state " + ident)["registers"]["1:101"] == struct.pack("<h", 16384).hex()
    emu.due(220)  # the other copies
    run(emu, "magnet %s out" % ident, 500)
    packets = other(emu.due(500))
    assert packets[0][1:] == (1, 0x8202, b"")
    assert run(emu, "state " + ident)["registers"]["1:101"] == "0000"
    assert emu.execute("magnet %s up" % ident, 0).startswith("ERR ")
    assert emu.execute("magnet %s in" % plug(emu, "keycap"), 0).startswith("ERR ")


def test_mute_get_ack_none():
    emu = Emulator()
    ident = plug(emu, "ring")
    device = bytes.fromhex(ident)
    emu.due(0)
    run(emu, "mute %s get" % ident)
    emu.receive(0x01, device, [(1, 0x1001, b"")], 0, 1)
    assert not emu.due(1)
    emu.receive(0x03, device, [(1, 0x2001, b"\x01\x00")], 7, 2)
    assert len(emu.due(2)) == 1  # the set is still acked
    run(emu, "mute %s ack" % ident)
    emu.receive(0x03, device, [(1, 0x2001, b"\x02\x00")], 8, 3)
    assert not emu.due(3)
    emu.receive(0x01, device, [(1, 0x1001, b"")], 0, 4)
    assert len(emu.due(4)) == 1  # gets answered again
    run(emu, "mute %s none" % ident)
    emu.receive(0x03, device, [(1, 0x2001, b"\x03\x00")], 9, 5)
    assert len(emu.due(5)) == 1
    assert emu.execute("mute %s loud" % ident, 0).startswith("ERR ")


def test_restart_refused_until_the_module_has_announced_since_its_start():
    emu = Emulator()
    ident = plug(emu, "ring")
    run(emu, "plug light")
    assert emu.execute("restart " + ident, 0).startswith("ERR restart not visible yet")
    emu.due(0)  # announces counter 1
    emu.due(523)  # announces counter 2
    emu.receive(0x03, bytes.fromhex(ident), [(1, 0x2001, b"\x09\x00")], 1, 530)
    emu.due(530)
    assert emu.execute("restart " + ident, 540) == "OK {}"
    assert emu.execute("restart " + ident, 540) == "ERR restart not visible yet"
    packets = emu.due(540)
    assert len(packets) == 1 and packets[0][2] == 0x0000
    assert packets[0][3][0] & 0x0F == 1
    state = run(emu, "state " + ident)
    assert state["registers"]["1:001"] == "64"
    assert state["restarts"] == 1  # the last counter announced: what the library saw


def test_a_second_restart_announces_the_same_counter():
    # The library takes a counter equal to the one before, below 15, for a restart.
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)  # announces counter 1
    emu.due(523)
    run(emu, "restart " + ident, 1000)
    run(emu, "after 400 restart " + ident, 1000)
    counters = []
    for t in range(1000, 2500):
        counters += [(t, p[3][0] & 0x0F) for p in emu.due(t) if p[1:3] == (0, 0)]
    assert counters == [(1000, 1), (1400, 1), (1923, 2), (2446, 3)]


def test_restart_can_delay_its_first_announce():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.due(523)
    run(emu, "press " + ident, 600)
    emu.due(600)
    assert run(emu, "restart %s 500" % ident, 1000) == {}
    assert emu.due(1000) is NOTHING  # no announce, and the copies of the old press are gone
    run(emu, "press " + ident, 1100)
    assert [p[2] for p in emu.due(1100)] == [0x8101]  # an event, counted from 1 again
    emu.receive(0x01, bytes.fromhex(ident), [(1, 0x1101, b"")], 1, 1150)
    assert [p[2] for p in emu.due(1150)] == [0x1101, 0x8101]  # an answer, and a copy
    assert run(emu, "state " + ident, 1200)["restarts"] == 0  # nothing announced yet
    assert emu.execute("restart " + ident, 1200) == "ERR restart not visible yet"
    assert [p[2] for p in emu.due(1498)] == [0x8101]  # the last copy, at 1220
    run(emu, "release " + ident, 1499)
    counters = []
    for t in range(1499, 2100):
        counters += [(t, p[3][0] & 0x0F) for p in emu.due(t) if p[1:3] == (0, 0)]
    assert counters == [(1500, 1), (2023, 2)]
    assert run(emu, "state " + ident, 2100)["restarts"] == 2


def test_an_unplug_or_a_replug_during_the_delay_of_a_restart():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "restart %s 500" % ident, 1000)
    run(emu, "unplug " + ident, 1100)
    for t in range(1100, 2100):
        assert emu.due(t) is NOTHING  # unplugged: the delay ends without an announce
    assert run(emu, "state " + ident, 2100)["restarts"] == 0
    # Plugged again it announces at once, as after any `replug`: what is left of a delay is cut.
    run(emu, "replug " + ident, 2100)
    assert emu.due(2100)[0][3][0] & 0x0F == 1
    run(emu, "restart %s 500" % ident, 2200)
    run(emu, "replug " + ident, 2300)
    assert emu.due(2300)[0][3][0] & 0x0F == 1
    assert emu.due(2700) is NOTHING  # not a second time at the end of the delay
    assert emu.due(2823)[0][3][0] & 0x0F == 2


def test_restart_without_a_delay_or_with_0_announces_at_once():
    for line in ("restart %s", "restart %s 0"):
        emu = Emulator()
        ident = plug(emu, "keycap")
        emu.due(0)
        run(emu, line % ident, 700)
        assert emu.due(700)[0][3][0] & 0x0F == 1


def test_restart_refuses_a_delay_that_is_not_a_count_of_ms():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    for line in ("restart %s -1", "restart %s soon", "restart %s 100 200"):
        assert emu.execute(line % ident, 100).startswith("ERR "), line
    assert emu.due(100) is NOTHING
    assert emu.due(523)[0][3][0] & 0x0F == 2  # no restart happened


def test_a_test_can_ask_whether_restart_takes_a_delay():
    # With the delay the emulator looks for the module; without it, it counts the arguments.
    answer = Emulator().execute("restart 0000000000000000 0", 0)
    assert answer == "ERR unknown module 0000000000000000"


def test_restart_resets_event_counter_and_registers():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.due(523)
    run(emu, "press " + ident, 600)
    emu.due(600)
    run(emu, "restart " + ident, 700)
    run(emu, "press " + ident, 800)
    packets = emu.due(800)
    assert [p[2] for p in packets if p[1] == 1] == [0x8101]  # counter back at 1


def test_a_restart_forgets_the_copies_not_sent_yet():
    # A copy sent after the restart announce would count as a new press for the library.
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.due(523)
    run(emu, "press " + ident, 600)
    assert len(button_events(emu, 600, 630)) == 2
    run(emu, "restart " + ident, 700)
    assert button_events(emu, 700, 1000) == []


def test_after_runs_later_and_drops_the_answer():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    assert emu.execute("after 300 release " + ident, 1000) == "OK {}"
    run(emu, "press " + ident, 1000)
    assert [p[2] for p in other(emu.due(1000))] == [0x8101]
    assert [p[2] for p in other(emu.due(1200))] == [0x8101] * 2  # the other copies
    got = other(emu.due(1300))
    assert [p[2] for p in got] == [0x8202]
    assert run(emu, "state " + ident)["registers"]["1:101"] == "0000"


def test_after_and_reset_clear_delayed_actions():
    emu = Emulator()
    ident = plug(emu, "keycap")
    run(emu, "after 100 press " + ident)
    run(emu, "reset")
    assert not emu.due(500)


def test_after_rejects_bad_arguments():
    emu = Emulator()
    assert emu.execute("after x press 1", 0).startswith("ERR ")
    assert emu.execute("after 100", 0).startswith("ERR ")


def test_stats_counts_and_resets():
    emu = Emulator()
    ident = plug(emu, "ring")
    device = bytes.fromhex(ident)
    emu.receive(0x00, device, [(0, 0x0000, b"\x01\x00\x00\x00")], 0, 0)  # an echo: not counted
    emu.receive(0x01, device, [(1, 0x1001, b""), (1, 0x1002, b"")], 0, 0)
    emu.receive(0x03, device, [(1, 0x2001, b"\x00\x00")], 3, 0)
    emu.receive(0x01, device, [(0, 0x0081, b"")], 0, 0)
    emu.bad_crc()
    emu.bad_crc(2)
    assert run(emu, "stats") == {"frames": 3, "gets": 2, "sets": 1, "commands": 1, "bad_crc": 3}
    assert run(emu, "stats") == {"frames": 0, "gets": 0, "sets": 0, "commands": 0, "bad_crc": 0}


def test_unknown_module_is_an_error():
    emu = Emulator()
    for line in ("state 0000000000000000", "unplug 0000000000000000", "restart 0000000000000000"):
        assert emu.execute(line, 0).startswith("ERR "), line


def test_execute_strips_trailing_cr_lf():
    assert Emulator().execute("hello\r\n", 0).startswith("OK ")


@pytest.mark.parametrize("kind", ["keycap", "rotary", "slider", "light", "magnet", "ring"])
def test_every_kind_plugs_and_announces(kind):
    emu = Emulator()
    ident = plug(emu, kind)
    assert emu.due(0)[0][0] == bytes.fromhex(ident)


def test_line_reader_drops_ctrl_c():
    reader = LineReader()
    assert reader.feed("\x03\x03hel") == []
    assert reader.feed("lo\x03\n") == ["hello"]


def test_line_reader_drops_an_overlong_line_and_reads_the_next():
    reader = LineReader()
    assert reader.feed("x" * 200) == []
    assert reader.feed("x" * 100) == []  # over 256 characters without a newline
    assert reader.rest == ""
    assert reader.feed("x" * 50 + "\nhello\n") == ["hello"]  # its end gets no answer
    assert reader.feed("y" * 300 + "\nstats\n") == ["stats"]  # whole in one piece: same


def test_line_reader_gives_the_shared_empty_value_for_no_data():
    assert LineReader().feed("") is NOTHING


def test_idle_due_returns_the_shared_empty_value_and_keeps_its_lists():
    emu = Emulator()
    ident = plug(emu, "keycap")
    run(emu, "press " + ident, 0)
    emu.due(0)
    emu.due(20)
    emu.due(120)  # announce and the three event copies are out
    lists = (emu.answers, emu.events, emu.delayed)
    run(emu, "release " + ident, 121)
    for t in (121, 141, 241):
        assert emu.due(t)  # the copies of the up
    lists = (emu.answers, emu.events, emu.delayed)
    for t in range(242, 523):
        assert emu.due(t) is NOTHING, t
    assert (emu.answers, emu.events, emu.delayed) == lists
    assert all(a is b for a, b in zip((emu.answers, emu.events, emu.delayed), lists))
    assert emu.due(523)  # the next announce is still due on time


def test_announce_wakes_up_after_plug_replug_and_restart():
    emu = Emulator()
    assert emu.due(0) is NOTHING
    ident = plug(emu, "keycap", now=10)
    assert len(emu.due(10)) == 1
    emu.due(510)
    run(emu, "unplug " + ident, 600)
    assert not emu.due(1010)
    run(emu, "replug " + ident, 1100)
    assert len(emu.due(1100)) == 1
    run(emu, "restart " + ident, 1200)
    assert emu.due(1200)[0][3][0] & 0x0F == 1


def test_delayed_reset_does_not_bring_back_older_actions():
    emu = Emulator()
    ident = plug(emu, "keycap")
    run(emu, "after 100 reset")
    run(emu, "after 200 plug slider")
    emu.due(100)
    assert emu.slots == {} and emu.delayed == []
    assert not emu.due(300)
    assert emu.execute("state " + ident, 300).startswith("ERR ")


def test_delayed_click_keeps_its_timing():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    run(emu, "after 100 click %s 2" % ident)
    got = []
    for t in range(500):
        got += [(t, p[2] & 0xFF) for p in other(emu.due(t))]
    assert [t for t, code in got if code == 1] == [100, 120, 200, 220]
    assert [t for t, code in got if code == 2] == [150, 170, 250, 270, 370]
    assert emu.delayed == []


def test_restart_of_an_unplugged_module_is_an_error():
    emu = Emulator()
    ident = plug(emu, "keycap")
    emu.due(0)
    emu.due(523)  # counter 2 announced
    run(emu, "unplug " + ident, 600)
    assert emu.execute("restart " + ident, 700) == "ERR module is unplugged"


def test_state_after_unplug_and_replug():
    emu = Emulator()
    ident = plug(emu, "keycap")
    assert run(emu, "state " + ident)["restarts"] == 0  # nothing announced yet
    emu.due(0)
    run(emu, "unplug " + ident)
    state = run(emu, "state " + ident)
    assert state["plugged"] is False and state["restarts"] == 1
    run(emu, "replug " + ident)
    assert run(emu, "state " + ident)["plugged"] is True


def test_plug_of_a_plugged_id_is_an_error():
    emu = Emulator()
    run(emu, "plug keycap 0102030405060708")
    assert emu.execute("plug ring 0102030405060708", 0) == "ERR id already plugged"
