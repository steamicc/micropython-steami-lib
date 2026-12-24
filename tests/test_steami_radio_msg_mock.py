"""Mock tests of steami.radio_msg, the frame codec of the radio messages.

The module is pure (no bluetooth, no machine): only micropython.const is faked.
tests/vectors/radio_msg.json is shared with the Arduino library, which ports
the same codec.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from tests.fake_machine import micropython_stub

ROOT = Path(__file__).parent.parent
VECTORS = json.loads((ROOT / "tests" / "vectors" / "radio_msg.json").read_text())
TICKS_PERIOD = 1 << 30


@pytest.fixture
def msg(monkeypatch):
    """Load the pure codec without importing the steami package."""
    monkeypatch.setitem(sys.modules, "micropython", micropython_stub)
    source = ROOT / "lib" / "steami" / "steami" / "radio_msg.py"
    spec = importlib.util.spec_from_file_location("radio_msg", source)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_encode_short(msg):
    assert msg.encode(5, 0x4CAE, 7, 0, b"hi") == [bytes([3, 5, 0xAE, 0x4C, 7, 0x01, 0]) + b"hi"]


def test_encode_splits_22(msg):
    frames = msg.encode(1, 2, 3, 0, bytes(range(60)))
    assert [f[5] for f in frames] == [0x03, 0x13, 0x23]
    assert all(len(f) <= 29 for f in frames)
    assert b"".join(f[7:] for f in frames) == bytes(range(60))


def test_empty_body_is_one_frame(msg):
    assert msg.encode(1, 2, 3, 0, b"") == [bytes([3, 1, 2, 0, 3, 0x01, 0])]


def test_too_long(msg):
    assert len(msg.encode(1, 2, 3, 0, b"x" * 128)) == 6
    with pytest.raises(ValueError, match="128 at most"):
        msg.encode(1, 2, 3, 0, b"x" * 129)


def test_roundtrip_utf8_split(msg):
    body = ("a" * 21 + "é" + "b").encode()
    frames = msg.encode(9, 0x1234, 200, 0, body)
    assert len(frames) == 2
    assert frames[0][-1] == body[21]  # the first byte of é ends the first frame
    r = msg.Reassembler()
    assert r.feed(frames[1], 0) is None
    assert r.feed(frames[0], 1) == (9, 0x1234, 200, 0, body)
    assert msg.parse_body(0, body) == (None, "a" * 21 + "éb")


@pytest.mark.parametrize("start", [0, TICKS_PERIOD - 5_000], ids=["normal", "wrap"])
def test_duplicate_ignored_then_expires(msg, start):
    frame = msg.encode(1, 2, 3, 0, b"hello")[0]
    r = msg.Reassembler()
    assert r.feed(frame, start) == (1, 2, 3, 0, b"hello")
    assert r.feed(frame, (start + 5_000) % TICKS_PERIOD) is None
    assert r.feed(frame, (start + 10_000) % TICKS_PERIOD) is None
    assert r.feed(frame, (start + 10_001) % TICKS_PERIOD) == (1, 2, 3, 0, b"hello")


def test_duplicate_of_multiframe_ignored(msg):
    frames = msg.encode(1, 2, 3, 0, b"x" * 50)
    r = msg.Reassembler()
    assert [r.feed(f, 0) is not None for f in frames] == [False, False, True]
    assert [r.feed(f, 100) for f in frames] == [None, None, None]


@pytest.mark.parametrize("start", [0, TICKS_PERIOD - 5_000], ids=["normal", "wrap"])
def test_incomplete_dropped_after_max_age(msg, start):
    frames = msg.encode(1, 2, 3, 0, b"x" * 50)
    r = msg.Reassembler()
    assert r.feed(frames[0], start) is None
    assert r.feed(frames[1], (start + 9_000) % TICKS_PERIOD) is None
    # The first two are forgotten: the last one alone does not complete anything.
    assert r.feed(frames[2], (start + 10_001) % TICKS_PERIOD) is None
    assert r.feed(frames[1], (start + 10_002) % TICKS_PERIOD) is None
    assert r.feed(frames[0], (start + 10_003) % TICKS_PERIOD) == (1, 2, 3, 0, b"x" * 50)


def test_the_oldest_incomplete_message_makes_room(msg):
    r = msg.Reassembler()
    frames = [msg.encode(1, sender, 3, 0, b"x" * 30) for sender in range(9)]
    for sender, (first, _) in enumerate(frames):
        assert r.feed(first, sender) is None
    assert len(r._open) == 8
    # The first of the 9 is lost, the others are still there.
    assert r.feed(frames[0][1], 20) is None
    for sender in range(2, 9):
        assert r.feed(frames[sender][1], 21) == (1, sender, 3, 0, b"x" * 30)


def test_the_oldest_complete_message_makes_room(msg):
    r = msg.Reassembler()
    frames = [msg.encode(1, sender, 3, 0, b"hi")[0] for sender in range(33)]
    for sender, frame in enumerate(frames):
        assert r.feed(frame, sender) == (1, sender, 3, 0, b"hi")
    assert len(r._done) == 32
    assert r.feed(frames[32], 40) is None  # a repeat, still remembered
    assert r.feed(frames[0], 41) == (1, 0, 3, 0, b"hi")  # forgotten: given again


@pytest.mark.parametrize("start", [0, TICKS_PERIOD - 5_000], ids=["normal", "wrap"])
def test_each_entry_expires_at_its_own_time(msg, start):
    a, b = (msg.encode(1, sender, 3, 0, b"hi")[0] for sender in (5, 6))
    r = msg.Reassembler()
    at = [(start + ms) % TICKS_PERIOD for ms in (0, 4_000, 10_001, 14_000, 14_001)]
    assert r.feed(a, at[0]) is not None
    assert r.feed(b, at[1]) is not None
    assert r.feed(a, at[2]) is not None
    assert r.feed(b, at[3]) is None
    assert r.feed(b, at[4]) is not None


def test_interleaved_senders(msg):
    a = msg.encode(1, 0x0A, 1, 0, b"A" * 30)
    b = msg.encode(1, 0x0B, 1, 0, b"B" * 30)
    r = msg.Reassembler()
    out = [r.feed(f, i) for i, f in enumerate([a[0], b[0], b[1], a[1]])]
    assert out == [None, None, (1, 0x0B, 1, 0, b"B" * 30), (1, 0x0A, 1, 0, b"A" * 30)]


def test_fifteen_frames_reassemble(msg):
    chunks = [bytes([65 + i]) * 22 for i in range(15)]
    frames = [bytes([3, 1, 2, 0, 9, (i << 4) | 15, 0]) + c for i, c in enumerate(chunks)]
    r = msg.Reassembler()
    out = [r.feed(f, 0) for f in reversed(frames)]
    assert out[:-1] == [None] * 14
    assert out[-1] == (1, 2, 9, 0, b"".join(chunks))


def test_invalid_frames_ignored(msg):
    r = msg.Reassembler()
    good = msg.encode(1, 2, 3, 0, b"ok")[0]
    for bad in (
        b"",
        good[:6],
        b"\x04" + good[1:],  # wrong marker
        good[:5] + b"\x00" + good[6:],  # total 0
        good[:5] + b"\x21" + good[6:],  # index 2 of 1
        good[:6] + b"\x04" + good[7:],  # unknown kind
    ):
        assert r.feed(bad, 0) is None
    assert r.feed(good, 0) == (1, 2, 3, 0, b"ok")


def test_body_value_kinds(msg):
    assert msg.body_of(1, "pi", 3) == b"pi\x003"
    assert msg.body_of(2, "x", 1.5) == b"x\x001.5"
    assert msg.body_of(3, "é", "ok") == "é".encode() + b"\x00ok"
    assert msg.body_of(0, None, "hé") == "hé".encode()
    assert msg.parse_body(2, b"x\x001.5") == ("x", 1.5)
    assert msg.parse_body(1, b"n\x00-12") == ("n", -12)
    assert msg.parse_body(3, b"t\x00a b") == ("t", "a b")
    assert msg.parse_body(3, b"t\x00") == ("t", "")


def test_parse_body_malformed_gives_none(msg):
    assert msg.parse_body(1, b"no separator") is None
    assert msg.parse_body(2, b"x") is None
    assert msg.parse_body(3, b"") is None
    assert msg.parse_body(1, b"n\x00abc") is None
    assert msg.parse_body(1, b"n\x001.5") is None
    assert msg.parse_body(2, b"n\x00abc") is None
    assert msg.parse_body(2, b"n\x00") is None
    assert msg.parse_body(0, b"\xff\xfe") is None
    assert msg.parse_body(3, b"n\x00\xc3") is None
    assert msg.parse_body(1, b"\xc3\x00" + b"1") is None
    assert msg.parse_body(4, b"n\x001") is None


@pytest.mark.parametrize(
    "args",
    [
        (256, 1, 1, 0),
        (-1, 1, 1, 0),
        (1, 65536, 1, 0),
        (1, -1, 1, 0),
        (1, 1, 256, 0),
        (1, 1, -1, 0),
        (1, 1, 1, 4),
        (1, 1, 1, -1),
    ],
)
def test_encode_rejects_out_of_range(msg, args):
    with pytest.raises(ValueError, match="expected"):
        msg.encode(*args, b"x")


def test_encode_accepts_range_limits(msg):
    assert msg.encode(255, 65535, 255, 3, b"")[0][:5] == bytes([3, 255, 255, 255, 255])
    assert msg.encode(0, 0, 0, 0, b"")[0][:5] == bytes([3, 0, 0, 0, 0])


def test_body_of_rejects_bad_input(msg):
    with pytest.raises(ValueError, match="kind"):
        msg.body_of(4, "n", "v")
    with pytest.raises(ValueError, match="kind"):
        msg.body_of(-1, "n", "v")
    with pytest.raises(ValueError, match="NUL"):
        msg.body_of(3, "a\x00b", "v")
    with pytest.raises(ValueError, match="NUL"):
        msg.body_of(1, None, 1)


@pytest.mark.parametrize(
    "case", VECTORS["bodies"], ids=lambda c: "%d-%s-%s" % (c["kind"], c["name"], c["value"])
)
def test_body_vectors(msg, case):
    body = bytes.fromhex(case["body_hex"])
    assert msg.body_of(case["kind"], case["name"], case["value"]) == body
    parsed = msg.parse_body(case["kind"], body)
    if case["kind"] == msg.KIND_FLOAT:
        assert parsed == (case["name"], float("%g" % case["value"]))
    else:
        assert parsed == (case["name"], case["value"])


@pytest.mark.parametrize("case", VECTORS["cases"], ids=lambda c: c["name"])
def test_vectors(msg, case):
    body = bytes.fromhex(case["body_hex"])
    frames = msg.encode(case["group"], case["sender"], case["msgid"], case["kind"], body)
    assert [f.hex() for f in frames] == case["frames_hex"]
    r = msg.Reassembler()
    out = [r.feed(f, 0) for f in reversed(frames)]
    assert out[-1] == (case["group"], case["sender"], case["msgid"], case["kind"], body)


def test_vectors_cover_extremes():
    counts = {len(c["frames_hex"]) for c in VECTORS["cases"]}
    assert len(VECTORS["cases"]) >= 6
    assert 1 in counts and 6 in counts
    assert any(c["body_hex"] == "" for c in VECTORS["cases"])


def test_body_of_bool_is_an_int(msg):
    assert msg.body_of(1, "ok", True) == b"ok\x001"
    assert msg.body_of(1, "ok", False) == b"ok\x000"


@pytest.mark.parametrize(
    "args",
    [
        (1, 5, 1),
        (1, None, 1),
        (1, b"n", 1),
        (2, "n", None),
        (2, "n", "x"),
        (1, "n", 1.5),
        (1, "n", "1"),
        (3, "n", 5),
        (0, None, 5),
        (0, None, None),
        (2, "n", float("nan")),
        (2, "n", float("inf")),
        (2, "n", -float("inf")),
    ],
)
def test_body_of_rejects_wrong_types_and_non_finite(msg, args):
    with pytest.raises(ValueError):
        msg.body_of(*args)


@pytest.mark.parametrize(
    "args", [("1", 1, 1, 0, b""), (1, None, 1, 0, b""), (1, 1, 1, 0, "x"), (1, 1, 1, 0, None)]
)
def test_encode_rejects_wrong_types(msg, args):
    with pytest.raises(ValueError):
        msg.encode(*args)


@pytest.mark.parametrize(
    "text", [b"nan", b"inf", b"-inf", b"NaN", b"Infinity", b"1e999", b"-1e999"]
)
def test_parse_body_non_finite_float_gives_none(msg, text):
    assert msg.parse_body(2, b"x\x00" + text) is None
