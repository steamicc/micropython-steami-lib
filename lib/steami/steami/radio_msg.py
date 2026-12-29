"""Radio messages: the frame codec of the kit's messages (no bluetooth here).

A message (a text, or a name with an integer, a float or a text) goes over
BLE legacy advertising, whose 31 bytes hold one AD structure of manufacturer
data and nothing else. A message of up to 128 bytes is therefore split into
numbered frames. The data of a frame, without the AD length and type bytes:

    [0]     MARKER (0x03)
    [1]     group
    [2..3]  sender, little-endian
    [4]     message id
    [5]     (index << 4) | total, total 1 to 15, index 0 to total - 1
    [6]     kind: KIND_STRING, KIND_INT, KIND_FLOAT or KIND_TEXT
    [7..28] a chunk of the body, 22 bytes at most

The body is UTF-8, cut on bytes (a character can straddle two frames) and
decoded once the message is complete. For the kinds 1 to 3 it is the name,
a NUL byte, then the value as text. An empty body is still one frame.

The Arduino library ports this codec and reuses tests/vectors/radio_msg.json.
"""

from micropython import const

MARKER = const(0x03)
CHUNK = const(22)
MAX_BODY = const(128)
KIND_STRING = const(0)
KIND_INT = const(1)
KIND_FLOAT = const(2)
KIND_TEXT = const(3)

_HEADER = const(7)
_OPEN_MAX = const(8)  # messages put together at once
_DONE_MAX = const(32)  # complete messages remembered, to drop their repeats
_TICKS_MASK = const(0x3FFFFFFF)  # time.ticks_ms() wraps at 2**30


def encode(
    group: int, sender: int, msgid: int, kind: "RadioMessageKind", body: bytes | bytearray
) -> list[bytes]:
    """Return the manufacturer data of each frame of a message (list of bytes)."""
    for label, v in (("group", group), ("sender", sender), ("msgid", msgid), ("kind", kind)):
        if not isinstance(v, int):
            raise ValueError("%s must be an int" % label)
    if not isinstance(body, (bytes, bytearray)):
        raise ValueError("body must be bytes")
    if not 0 <= group <= 255:
        raise ValueError("group is %d, 0 to 255 expected" % group)
    if not 0 <= sender <= 0xFFFF:
        raise ValueError("sender is %d, 0 to 65535 expected" % sender)
    if not 0 <= msgid <= 255:
        raise ValueError("msgid is %d, 0 to 255 expected" % msgid)
    if not KIND_STRING <= kind <= KIND_TEXT:
        raise ValueError("kind is %d, 0 to 3 expected" % kind)
    n = len(body)
    if n > MAX_BODY:
        raise ValueError("body is %d bytes, %d at most" % (n, MAX_BODY))
    total = (n + CHUNK - 1) // CHUNK or 1
    lo, hi = sender & 0xFF, sender >> 8
    return [
        bytes((MARKER, group, lo, hi, msgid, (i << 4) | total, kind))
        + body[i * CHUNK : (i + 1) * CHUNK]
        for i in range(total)
    ]


def body_of(kind: "RadioMessageKind", name: str | None, value: float | str) -> bytes:
    """Return the body of a message: the text, or name, NUL and value as text.

    Raises ValueError for a name that is not a text without NUL, a value of
    the wrong type for the kind (a bool counts as the int 0 or 1) and a nan
    or an infinity (they would not be read back).
    """
    if not KIND_STRING <= kind <= KIND_TEXT:
        raise ValueError("kind is %d, 0 to 3 expected" % kind)
    if kind == KIND_STRING:
        if not isinstance(value, str):
            raise ValueError("value must be a text")
        return value.encode()
    if not isinstance(name, str) or "\x00" in name:
        raise ValueError("name must be a text without NUL")
    if kind == KIND_INT:
        if not isinstance(value, int):
            raise ValueError("value must be an int")
        text = str(int(value))  # True is sent as 1
    elif kind == KIND_FLOAT:
        if not isinstance(value, (int, float)):
            raise ValueError("value must be a number")
        if value - value != 0:  # nan and inf give nan
            raise ValueError("value must be a finite number")
        text = "%g" % value
    else:
        if not isinstance(value, str):
            raise ValueError("value must be a text")
        text = value
    return name.encode() + b"\x00" + text.encode()


def parse_body(kind: int, body: bytes | bytearray) -> tuple[str | None, int | float | str] | None:
    """Return (None, text) for a string, (name, value) for the other kinds.

    The body comes from the air, so a malformed one (no NUL, invalid UTF-8,
    a value that is not a number, an unknown kind) gives None, never an error.
    """
    try:
        if kind == KIND_STRING:
            return None, str(body, "utf-8")
        sep = body.index(b"\x00")
        name = str(body[:sep], "utf-8")
        text = str(body[sep + 1 :], "utf-8")
        if kind == KIND_INT:
            return name, int(text)
        if kind == KIND_FLOAT:
            number = float(text)
            if number - number != 0:  # nan and inf give nan: not a value
                return None
            return name, number
        if kind == KIND_TEXT:
            return name, text
    except ValueError:  # includes UnicodeError
        pass
    return None


class Reassembler(object):
    """Put the frames back together, whatever their order, sender by sender.

    A message is told by (sender, msgid). Once complete it is not given again
    for max_age_ms (a sender repeats its frames), and one left incomplete is
    forgotten after max_age_ms. 8 incomplete and 32 complete messages are
    kept at most: beyond, the oldest makes room.
    """

    def __init__(self, max_age_ms: float = 10000) -> None:
        self._max_age = max_age_ms
        self._open = {}  # (sender, msgid) -> [start, group, kind, total, parts, count]
        self._done = {}  # (sender, msgid) -> [time of completion]
        self._since = 0  # no entry of the tables is older than this

    def reset(self) -> None:
        """Forget incomplete messages and recent completions."""
        self._open.clear()
        self._done.clear()

    def _forget(self, now):
        # Nothing to do, and nothing allocated, until the oldest entry expires.
        if (now - self._since) & _TICKS_MASK <= self._max_age:
            return
        oldest = 0
        for table in (self._open, self._done):
            for k in list(table):
                age = (now - table[k][0]) & _TICKS_MASK
                if age > self._max_age:
                    del table[k]
                elif age > oldest:
                    oldest = age
        self._since = (now - oldest) & _TICKS_MASK

    @staticmethod
    def _make_room(table, size, now):
        if len(table) >= size:
            del table[max(table, key=lambda k: (now - table[k][0]) & _TICKS_MASK)]

    def feed(
        self, data: bytes | bytearray | memoryview, now_ms: int
    ) -> "tuple[int, int, int, RadioMessageKind, bytes] | None":
        """Take a frame; return (group, sender, msgid, kind, body) when a message completes."""
        self._forget(now_ms)
        if len(data) < _HEADER or data[0] != MARKER:
            return None
        total = data[5] & 0x0F
        index = data[5] >> 4
        kind = data[6]
        if total == 0 or index >= total or kind > KIND_TEXT:
            return None
        key = (data[2] | data[3] << 8, data[4])
        if key in self._done:
            # Repeats do not extend the window measured from completion.
            return None
        msg = self._open.get(key)
        if msg is None:
            self._make_room(self._open, _OPEN_MAX, now_ms)
            msg = self._open[key] = [now_ms, data[1], kind, total, [None] * total, 0]
        elif msg[2] != kind or msg[3] != total or msg[1] != data[1]:
            return None
        if msg[4][index] is not None:
            return None
        msg[4][index] = bytes(data[_HEADER:])
        msg[5] += 1
        if msg[5] < total:
            return None
        del self._open[key]
        self._make_room(self._done, _DONE_MAX, now_ms)
        self._done[key] = [now_ms]
        return msg[1], key[0], key[1], kind, b"".join(msg[4])
