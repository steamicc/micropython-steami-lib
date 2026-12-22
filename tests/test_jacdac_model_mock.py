"""The shared Jacdac module model (tests/jacdac_emulator/jacdac_model.py)."""

import struct

from tests.fake_machine import jacdac_line  # noqa: F401  (puts the model on sys.path)

from jacdac_model import ModuleModel, make_module  # isort: skip  # noqa: E402

ID = bytes(range(1, 9))


def test_announce_payload_carries_restarts_and_classes():
    payload = make_module("rotary", ID).announce_payload()
    assert payload[0] & 0x0F == 1
    assert struct.unpack("<II", payload[4:12]) == (0x10FA29C9, 0x1473A263)


def test_climb_stops_at_15():
    module = make_module("keycap", ID)
    for _ in range(20):
        module.climb()
    assert module.restarts == 15
    assert module.announce_payload()[0] & 0x0F == 15


def test_get_answers_known_register_only():
    module = make_module("keycap", ID)
    assert module.handle(0x01, ID, 1, 0x1101, b"", 0) == [(1, 0x1101, b"\x00\x00")]
    assert module.handle(0x01, ID, 1, 0x1555, b"", 0) == []


def test_set_stores_and_acks_with_crc():
    module = make_module("ring", ID)
    assert module.handle(0x03, ID, 1, 0x2001, b"\x10\x00", 0xBEEF) == [(0x3F, 0xBEEF, b"")]
    assert module.registers[(1, 0x001)] == b"\x10\x00"
    assert module.handle(0x01, ID, 1, 0x2001, b"\x20\x00", 0xBEEF) == []
    assert module.writes == [(1, 1, b"\x10\x00"), (1, 1, b"\x20\x00")]


def test_event_counter_wraps_to_1():
    module = make_module("keycap", ID)
    events = [module.event(1, 1) for _ in range(128)]
    assert events[0][1] == 0x8000 | 1 << 8 | 1
    assert events[126][1] == 0x8000 | 127 << 8 | 1
    assert events[127][1] == 0x8000 | 1 << 8 | 1


def test_announce_payload_is_the_one_of_the_kit_light_sensor():
    module = make_module("light", ID)
    for _ in range(14):
        module.climb()
    # Read on the kit A: status light, acks and broadcast supported, restart counter 15.
    assert module.announce_payload() == bytes.fromhex("1f0300001c9adc17")


def test_product_ids_are_those_of_the_kit_modules():
    products = {"keycap": 926152985, "slider": 1054684252, "light": 1017391393}
    products["magnet"] = 1018441315
    for kind, product in products.items():
        assert make_module(kind, ID).registers[(0, 0x181)] == struct.pack("<I", product), kind


def test_make_module_ring_defaults():
    module = make_module("ring", ID)
    assert module.kind == "ring"
    assert module.registers[(1, 0x182)] == b"\x08\x00"
    assert module.registers[(1, 0x001)] == b"\x64"  # brightness, u0.8
    assert module.registers[(1, 0x007)] == b"\x4b\x00"  # max_power, 75 mA
    assert module.registers[(1, 0x107)] == b"\x02"  # variant
    assert module.registers[(0, 0x181)] == struct.pack("<I", 924243657)
    assert len(module.registers[(1, 0x002)]) == 24
    other = make_module("ring", ID)
    other.registers[(1, 0x182)] = b"\x01\x00"
    assert module.registers[(1, 0x182)] == b"\x08\x00"


def test_registers_are_those_the_kit_modules_answer():
    def answers(kind, index):
        module = make_module(kind, ID)
        found = {}
        for reg in range(1, 0x190):
            for _, _, payload in module.handle(0x01, ID, index, 0x1000 | reg, b"", 0):
                found[reg] = payload.hex()
        return found

    sensor = {0x003: "00", 0x004: "64000000"}
    button = {**sensor, 0x101: "0000", 0x180: "00"}
    assert answers("keycap", 1) == button
    assert answers("rotary", 1) == {**sensor, 0x101: "00000000", 0x180: "1400", 0x181: "01"}
    assert answers("rotary", 2) == button
    assert answers("slider", 1) == {**sensor, 0x101: "0000", 0x107: "01"}
    assert answers("magnet", 1) == {**sensor, 0x101: "0000", 0x107: "01"}
    assert answers("light", 1) == {**sensor, 0x101: "0000"}  # its variant was not read
    ring = {0x001: "64", 0x002: "00" * 24, 0x007: "4b00", 0x107: "02", 0x180: "64", 0x182: "0800"}
    assert answers("ring", 1) == ring


def test_ring_actual_brightness_follows_the_brightness():
    module = make_module("ring", ID)
    module.handle(0x01, ID, 1, 0x2001, b"\x1a", 0)
    assert module.registers[(1, 0x180)] == b"\x1a"


def test_set_of_a_register_the_service_lacks_is_acked_and_dropped():
    module = make_module("ring", ID)
    assert module.handle(0x03, ID, 1, 0x2003, b"\xff", 0xBEEF) == [(0x3F, 0xBEEF, b"")]
    assert module.writes == [(1, 0x003, b"\xff")]
    assert module.handle(0x01, ID, 1, 0x1003, b"", 0) == []


def test_frames_without_command_flag_are_ignored():
    module = ModuleModel(ID, (0x1473A263,), {0x101: b"\x01\x00"})
    assert module.handle(0x00, ID, 1, 0x1101, b"", 0) == []
    assert module.commands == []


def test_answers_gets_false_mutes_gets_only():
    module = make_module("keycap", ID)
    module.answers_gets = False
    assert module.handle(0x01, ID, 1, 0x1101, b"", 0) == []
    assert module.handle(0x03, ID, 1, 0x2101, b"\x01\x00", 7) == [(0x3F, 7, b"")]


def test_broadcast_without_command_flag_is_ignored():
    module = make_module("keycap", ID)
    module.answers_services = True
    broadcast = b"\x00" * 4 + b"\xaa" * 4
    assert module.handle(0x04, broadcast, 0, 0x0000, b"", 0) == []
    assert module.handle(0x05, broadcast, 0, 0x0000, b"", 0) == [
        (0, 0x0000, module.announce_payload())
    ]


def test_get_of_unknown_register_is_recorded_without_answer():
    module = make_module("keycap", ID)
    assert module.handle(0x01, ID, 1, 0x1555, b"", 0) == []
    assert module.commands == [(1, 0x1555, b"")]
