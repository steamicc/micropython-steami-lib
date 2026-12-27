"""The kit B modules of the Jacdac emulator: command core, then the real lib/jacdac on a fake wire."""

import json
import struct

import pytest

from tests.test_jacdac_emulator_core_mock import other, plug, run
from tests.test_jacdac_emulator_wire_mock import rig  # noqa: F401  (fixture)

from emulator_core import Emulator  # isort: skip  # noqa: E402

READ = 0x1101
STATUS = 0x1103
WAKE = 0x2001


def ask(emu, ident, index, command, now, payload=b""):
    """The answers to one packet of the board, without the announces and the acks."""
    emu.receive(0x01, bytes.fromhex(ident), [(index, command, payload)], 0x1234, now)
    return [p[3] for p in other(emu.due(now)) if p[2] == command]


def gesture_codes(emu, now):
    return [p[2] & 0xFF for p in other(emu.due(now)) if p[2] & 0x8000]


# Command core


@pytest.mark.parametrize(
    ("kind", "classes", "product"),
    [
        ("env", ["1421bac7", "16c810b8"], "d2b4863b"),
        ("accelerometer", ["1f140409"], "1c1e773d"),
        ("relay", ["183fe656"], "951a7f31"),
        ("haptic", ["183fc4a2"], "869ef031"),
        ("servo", ["12fc9103", "12fc9103"], "1265be36"),
        ("strip", ["126f00e0"], "e48a9d3d"),
        ("power", ["1fa4c95a"], "f1ae8b3c"),
    ],
)
def test_services_and_product_read_on_the_kit(kind, classes, product):
    emu = Emulator()
    ident = plug(emu, kind)
    announce = emu.due(0)[0][3]
    found = struct.unpack("<%dI" % len(classes), announce[4:])
    assert ["%08x" % c for c in found] == classes
    assert run(emu, "state " + ident)["registers"]["0:181"] == product


def test_env_sensor_sleeps_until_it_is_woken():
    emu = Emulator()
    ident = plug(emu, "env")
    assert ask(emu, ident, 1, STATUS, 10) == [b"\x03\x00\x00\x00"]
    ask(emu, ident, 1, WAKE, 20, b"\x01")
    ask(emu, ident, 2, WAKE, 20, b"\x01")
    assert ask(emu, ident, 1, READ, 128) == []
    assert ask(emu, ident, 1, STATUS, 128) == [b"\x01\x00\x00\x00"]
    assert len(ask(emu, ident, 2, READ, 129)) == 1  # humidity: 109 ms
    assert ask(emu, ident, 1, READ, 194) == []
    assert len(ask(emu, ident, 1, READ, 195)) == 1  # temperature: 175 ms


def test_env_sensor_is_ready_only_once_a_reading_is_asked():
    emu = Emulator()
    ident = plug(emu, "env")
    ask(emu, ident, 1, WAKE, 0, b"\x01")
    ask(emu, ident, 2, WAKE, 0, b"\x01")
    assert ask(emu, ident, 1, STATUS, 4000) == [b"\x01\x00\x00\x00"]
    run(emu, "climate %s 30 80" % ident, 4000)
    assert ask(emu, ident, 1, READ, 4001) == [struct.pack("<i", 30 * 1024)]
    assert ask(emu, ident, 1, STATUS, 4002) == [b"\x00\x00\x00\x00"]
    assert ask(emu, ident, 2, STATUS, 4003) == [b"\x01\x00\x00\x00"]  # not asked yet
    ask(emu, ident, 1, WAKE, 4010, b"\x00")
    ask(emu, ident, 1, WAKE, 4020, b"\x01")
    assert ask(emu, ident, 1, STATUS, 8000) == [b"\x01\x00\x00\x00"]  # to ask again


def test_a_streamed_reading_makes_the_env_sensor_ready():
    emu = Emulator()
    ident = plug(emu, "env")
    ask(emu, ident, 1, 0x2003, 0, b"\x02")
    assert ask(emu, ident, 1, STATUS, 190) == [b"\x01\x00\x00\x00"]
    emu.due(204)
    assert ask(emu, ident, 1, STATUS, 205) == [b"\x00\x00\x00\x00"]


def test_a_reading_asked_wakes_the_accelerometer_and_answers_zeros_meanwhile():
    emu = Emulator()
    ident = plug(emu, "accelerometer")
    assert ask(emu, ident, 1, READ, 10) == [bytes(12)]
    assert ask(emu, ident, 1, READ, 86) == [bytes(12)]
    # flat, components up: the raw z of the module is +1
    assert ask(emu, ident, 1, READ, 87) == [struct.pack("<3i", 0, 0, 1 << 20)]


def test_intensity_zero_puts_the_sensor_back_to_sleep():
    emu = Emulator()
    ident = plug(emu, "accelerometer")
    ask(emu, ident, 1, WAKE, 0, b"\x01")
    assert ask(emu, ident, 1, STATUS, 100) == [b"\x00\x00\x00\x00"]
    ask(emu, ident, 1, WAKE, 110, b"\x00")
    assert ask(emu, ident, 1, STATUS, 120) == [b"\x03\x00\x00\x00"]


def test_a_streaming_request_of_a_sleeping_sensor_sends_no_missing_reading():
    emu = Emulator()
    ident = plug(emu, "env")
    ask(emu, ident, 1, 0x2003, 0, b"\x03")
    sent = [t for t in range(1, 600) for p in other(emu.due(t)) if p[2] == READ]
    assert sent == [204, 306]  # the one due at 102 ms is skipped: awake at 175 ms only


@pytest.mark.parametrize("kind", ["accelerometer", "env", "moisture"])
def test_sleep_ends_the_stream_and_the_sensor_can_wake_again(kind):
    emu = Emulator()
    ident = plug(emu, kind)
    ask(emu, ident, 1, 0x2003, 0, b"\x09")
    emu.due(204)
    ask(emu, ident, 1, WAKE, 210, b"\x00")
    assert [p for t in range(211, 700) for p in other(emu.due(t)) if p[2] == READ] == []
    assert ask(emu, ident, 1, STATUS, 700) == [b"\x03\x00\x00\x00"]
    assert ask(emu, ident, 1, 0x1003, 701) == [b"\x00"]
    ask(emu, ident, 1, WAKE, 710, b"\x01")
    reading = ask(emu, ident, 1, READ, 1000)
    assert reading and any(reading[0])


def test_a_restart_puts_the_sensor_back_to_sleep_and_keeps_the_room():
    emu = Emulator()
    ident = plug(emu, "env")
    run(emu, "climate %s 30 80" % ident)
    ask(emu, ident, 1, WAKE, 0, b"\x01")
    emu.due(523)
    emu.due(1046)
    run(emu, "restart " + ident, 1100)
    assert ask(emu, ident, 1, STATUS, 1110) == [b"\x03\x00\x00\x00"]
    ask(emu, ident, 1, WAKE, 1110, b"\x01")
    assert ask(emu, ident, 1, READ, 1300) == [struct.pack("<i", 30 * 1024)]


def test_gesture_sends_the_code_of_the_module_when_awake():
    emu = Emulator()
    ident = plug(emu, "accelerometer")
    run(emu, "gesture %s shake" % ident, 5)
    assert gesture_codes(emu, 5) == []  # asleep: told to nobody
    ask(emu, ident, 1, WAKE, 10, b"\x01")
    expected = {"tilt_left": 0x81, "tilt_down": 0x83, "face_up": 0x86, "shake": 0x8B, "2g": 0x8C}
    for n, (name, code) in enumerate(expected.items()):
        now = 200 + 200 * n
        run(emu, "gesture %s %s" % (ident, name), now)
        assert gesture_codes(emu, now) == [code]
        emu.due(now + 150)  # the two other copies


def test_one_wrong_argument_is_an_error_and_changes_nothing():
    emu = Emulator()
    env, acc, relay = (plug(emu, kind) for kind in ("env", "accelerometer", "relay"))
    before = [run(emu, "state " + ident)["registers"] for ident in (env, acc, relay)]
    for line in (
        "climate %s 20" % env,
        "climate %s 20 101" % env,
        "climate %s 20 40" % acc,
        "climate %s nan 40" % env,
        "force %s 0 0" % acc,
        "force %s 0 0 nan" % acc,
        "force %s 0 0 9000" % acc,
        "force %s 0 0 1" % relay,
        "gesture %s jump" % acc,
        "gesture %s shake" % env,
        "power %s overload" % relay,
        "level %s 20" % relay,
    ):
        assert emu.execute(line, 0).startswith("ERR "), line
    assert [run(emu, "state " + ident)["registers"] for ident in (env, acc, relay)] == before


def test_power_status_is_told_by_an_event():
    emu = Emulator()
    ident = plug(emu, "power")
    assert ask(emu, ident, 1, 0x1181, 0) == [b"\x01"]
    run(emu, "power %s overload" % ident, 10)
    events = [p for p in other(emu.due(10)) if p[2] & 0x8000]
    assert [(p[1], p[2] & 0xFF, p[3]) for p in events] == [(1, 0x03, b"\x02")]
    assert ask(emu, ident, 1, 0x1181, 11) == [b"\x02"]


def test_strip_keeps_the_pixels_shown_not_the_programs():
    emu = Emulator()
    ident = plug(emu, "strip")
    emu.receive(1, bytes.fromhex(ident), [(1, 0x2081, b"\x03\x00")], 0, 0)
    pattern = b"\xd0\xc0\x02" + b"\x01\x02\x03\x04\x05\x06" + b"\xd5\x00"
    for _ in range(40):
        emu.receive(1, bytes.fromhex(ident), [(1, 0x81, pattern)], 0, 0)
    state = run(emu, "state " + ident)
    assert state["pixels"] == "010203040506010203"  # two colours repeated along three LEDs
    assert state["shows"] == 40
    assert state["commands"] == []
    emu.receive(1, bytes.fromhex(ident), [(1, 0x81, b"\xd1\x05")], 0, 0)
    state = run(emu, "state " + ident)
    assert state["commands"] == [[1, 0x81, "d105"]]  # a program it does not know: kept as is
    assert state["shows"] == 40


@pytest.mark.parametrize(
    "program",
    [
        b"",
        b"\xd0\xc0",
        b"\xd0\xc0\x02\x01\x02\x03\xd5\x00",  # a colour is missing
        b"\xd0\xc0\x01\x01\x02\x03\xd5",  # no duration
        b"\xd0\xc0\x01\x01\x02\x03\xd5\x00\xd0\xc0\x01\x04\x05\x06\xd5\x00",
    ],
)
def test_any_other_strip_program_is_kept_and_draws_nothing(program):
    emu = Emulator()
    ident = plug(emu, "strip")
    emu.receive(1, bytes.fromhex(ident), [(1, 0x81, program)], 0, 0)
    state = run(emu, "state " + ident)
    assert (state["shows"], state["commands"]) == (0, [[1, 0x81, program.hex()]])


def test_a_short_strip_length_does_not_stop_the_emulator():
    emu = Emulator()
    ident = plug(emu, "strip")
    emu.receive(1, bytes.fromhex(ident), [(1, 0x2081, b"\x02")], 0, 0)
    emu.receive(1, bytes.fromhex(ident), [(1, 0x81, b"\xd0\xc0\x01\x01\x02\x03\xd5\x00")], 0, 0)
    assert run(emu, "state " + ident)["pixels"] == "010203" * 2


def test_restarted_strip_is_dark():
    emu = Emulator()
    ident = plug(emu, "strip")
    emu.receive(1, bytes.fromhex(ident), [(1, 0x81, b"\xd0\xc0\x01\x09\x09\x09\xd5\x00")], 0, 0)
    emu.due(0)
    emu.due(523)
    run(emu, "restart " + ident, 600)
    assert set(run(emu, "state " + ident, 600)["pixels"]) <= {"0"}


def test_cold_replug_starts_the_module_again():
    emu = Emulator()
    ident = plug(emu, "relay")
    emu.receive(1, bytes.fromhex(ident), [(1, 0x2001, b"\x01")], 0, 0)
    emu.due(0)
    emu.due(523)
    run(emu, "unplug " + ident, 600)
    run(emu, "replug %s cold" % ident, 700)
    state = run(emu, "state " + ident, 700)
    assert (state["plugged"], state["registers"]["1:001"]) == (True, "00")
    announces = [p for p in emu.due(700) if p[1:3] == (0, 0)]
    assert [p[3][0] & 0x0F for p in announces] == [1]
    run(emu, "unplug " + ident, 800)
    assert emu.execute("replug %s warm" % ident, 900).startswith("ERR ")


# The real library on the simulated wire


def advance(rig, ms):  # noqa: F811
    rig.clock.advance(ms * 1000)


def test_library_reads_the_climate(rig):  # noqa: F811
    ident = rig.plug("env")
    rig.cmd("climate %s 26.5 85" % ident)
    rig.discover()
    sensor = rig.jd.EnvSensor()
    assert sensor.temperature() == pytest.approx(26.5, abs=0.01)
    assert sensor.humidity() == pytest.approx(85, abs=0.01)


def test_library_reads_the_climate_after_the_supply_was_cut(rig):  # noqa: F811
    ident = rig.plug("env")
    rig.cmd("climate %s 26.5 85" % ident)
    rig.discover()
    sensor = rig.jd.EnvSensor()
    assert sensor.temperature() == pytest.approx(26.5, abs=0.01)
    rig.cmd("unplug " + ident)
    advance(rig, 2500)
    rig.cmd("replug %s cold" % ident)
    advance(rig, 50)
    assert sensor.temperature() == pytest.approx(26.5, abs=0.01)
    assert sensor.humidity() == pytest.approx(85, abs=0.01)


def test_library_corrects_the_axes_and_the_gestures(rig):  # noqa: F811
    ident = rig.plug("accelerometer")
    rig.discover()
    sensor = rig.jd.Accelerometer()
    assert sensor.read() == pytest.approx((0, 0, -1))
    rig.cmd("force %s -1 0.5 0.25" % ident)
    advance(rig, 60)  # the library reuses a reply younger than 50 ms
    assert sensor.read() == pytest.approx((-1, 0.5, 0.25), abs=0.001)
    for name in sensor.GESTURES:
        rig.cmd("gesture %s %s" % (ident, name))
        advance(rig, 150)
        assert [g for g in sensor.GESTURES if sensor.was_gesture(g)] == [name]


def test_library_drives_the_relay_and_sees_it_open_after_a_restart(rig):  # noqa: F811
    rig.plug("power")
    ident = rig.plug("relay")
    rig.discover()
    relay = rig.jd.Relay()
    relay.on()
    assert relay.is_on()
    advance(rig, 1200)
    rig.cmd("restart " + ident)
    advance(rig, 50)
    assert not relay.is_on()


def test_library_asks_for_the_power_module_only_without_it(rig, capsys):  # noqa: F811
    relay_id = rig.plug("relay")
    rig.discover()
    rig.jd.Relay().on()
    assert "J05" in capsys.readouterr().out
    rig.cmd("reset")
    rig.plug("power")
    rig.cmd("plug relay ee0a0000000000ff")
    advance(rig, 2500)
    rig.jd.Relay().on()
    assert "J05" not in capsys.readouterr().out
    assert relay_id != "ee0a0000000000ff"


@pytest.mark.parametrize("output", [1, 2])
def test_servo_tells_its_limits_and_keeps_to_them(output):
    emu = Emulator()
    ident = plug(emu, "servo")
    limits = [ask(emu, ident, output, reg, 10)[0] for reg in (0x1110, 0x1111)]
    assert limits == [struct.pack("<i", 0), struct.pack("<i", 180 << 16)]
    for asked, kept in ((-45, 0), (0, 0), (90.5, 90.5), (180, 180), (270, 180)):
        ask(emu, ident, output, 0x2002, 20, struct.pack("<i", int(asked * 65536)))
        assert ask(emu, ident, output, 0x1002, 20) == [struct.pack("<i", int(kept * 65536))]


def test_library_drives_two_servos_again_after_a_restart(rig):  # noqa: F811
    rig.plug("power")
    ident = rig.plug("servo")
    rig.discover()
    one, two = rig.jd.Servo(output=1), rig.jd.Servo(output=2)
    one.set_angle(45)
    two.set_angle(-30)
    registers = rig.cmd("state " + ident)["registers"]
    assert registers["1:002"] == struct.pack("<i", 45 << 16).hex()
    assert registers["2:002"] == "00000000"  # -30 is under its lowest angle
    assert registers["1:001"] == registers["2:001"] == "01"
    advance(rig, 1200)
    rig.cmd("restart " + ident)
    advance(rig, 50)
    assert rig.cmd("state " + ident)["registers"]["1:001"] == "00"
    one.set_angle(10)
    assert rig.cmd("state " + ident)["registers"]["1:001"] == "01"


def test_library_vibrates_the_haptic(rig):  # noqa: F811
    ident = rig.plug("haptic")
    rig.discover()
    rig.jd.Haptic().vibrate(400, 100)
    advance(rig, 5)
    assert rig.cmd("state " + ident)["commands"] == [[1, 0x80, "32ff"]]


@pytest.mark.parametrize("length", [10, 75])
def test_library_lights_the_strip(rig, length):  # noqa: F811
    rig.plug("power")
    ident = rig.plug("strip")
    rig.discover()
    strip = rig.jd.RgbStrip(length=length)
    strip.fill((1, 2, 3))
    strip.set_pixel(length - 1, (9, 8, 7))
    strip.show()
    advance(rig, 5)
    state = rig.cmd("state " + ident)
    assert state["pixels"] == "010203" * (length - 1) + "090807"
    assert state["shows"] == 2


def test_library_hears_the_overload_of_one_of_the_two_channels(rig):  # noqa: F811
    channels = [rig.plug("power"), rig.plug("power")]
    rig.discover()
    power = rig.jd.PowerModule()
    assert power.status() == "POWERING"
    assert not power.was_overloaded()
    rig.cmd("power %s overload" % channels[1])
    advance(rig, 150)
    assert power.status() == "OVERLOAD"
    assert power.was_overloaded()
    rig.cmd("power %s powering" % channels[1])
    advance(rig, 150)
    assert power.status() == "POWERING"
    assert not power.was_overloaded()


def test_every_kind_answers_a_state_that_fits_a_json_line():
    emu = Emulator()
    for kind in ("env", "accelerometer", "relay", "haptic", "servo", "strip", "power"):
        assert json.dumps(run(emu, "state " + plug(emu, kind)))


# A module that restarts, or a lost frame (issue #874)


@pytest.mark.parametrize("age", [100, 20])
def test_strip_gets_its_length_again_after_a_restart(rig, age):  # noqa: F811
    rig.plug("power")
    ident = rig.plug("strip")
    rig.discover()
    strip = rig.jd.RgbStrip(length=30)
    strip.fill((1, 2, 3))
    advance(rig, 1200)
    strip._services[0].length()  # a reply the bus keeps for 50 ms
    advance(rig, age)
    rig.cmd("restart " + ident)
    advance(rig, 10)
    strip.fill((1, 2, 3))
    advance(rig, 5)
    assert rig.cmd("state " + ident)["pixels"] == "010203" * 30


def test_accelerometer_read_before_the_announce_of_its_restart(rig):  # noqa: F811
    ident = rig.plug("accelerometer")
    rig.discover()
    sensor = rig.jd.Accelerometer()
    assert sensor.read() == pytest.approx((0, 0, -1))
    advance(rig, 1200)
    slot = rig.emulator.slots[bytes.fromhex(ident)]
    rig.emulator._power_up(slot, rig.now())
    slot.next_announce = rig.now() + 260  # the first announce of a module that starts
    rig.emulator.next_announce = slot.next_announce
    for _ in range(12):
        assert sensor.read() == pytest.approx((0, 0, -1))
        advance(rig, 60)


def test_free_fall_is_a_true_reading(rig):  # noqa: F811
    ident = rig.plug("accelerometer")
    rig.discover()
    sensor = rig.jd.Accelerometer()
    sensor.read()
    rig.cmd("force " + ident + " 0 0 0")
    advance(rig, 60)
    start = rig.now()
    assert sensor.read() == (0, 0, 0)
    assert rig.now() - start < 100  # not woken again: 200 ms


@pytest.mark.parametrize("lost", ["clear", "answer"])
def test_a_lost_strip_frame_is_sent_again(rig, lost):  # noqa: F811
    rig.plug("power")
    ident = rig.plug("strip")
    rig.discover()
    strip = rig.jd.RgbStrip(length=10)
    strip.fill((1, 2, 3))
    advance(rig, 5)
    model = rig.emulator.slots[bytes.fromhex(ident)].model
    handle = model.handle
    dropped = []
    frames = []

    def lossy(flags, device_id, index, command, payload, crc):
        if command == 0x81:
            frames.append(payload)
        if command == 0x81 and not dropped:
            dropped.append(payload)
            if lost == "answer":
                handle(flags, device_id, index, command, payload, crc)
            return []
        return handle(flags, device_id, index, command, payload, crc)

    model.handle = lossy
    strip.clear()
    advance(rig, 5)
    assert len(frames) == 2
    assert rig.cmd("state " + ident)["pixels"] == "000000" * 10
