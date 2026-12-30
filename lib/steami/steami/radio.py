"""Radio: BLE advertising between boards, without asyncio or connection.

A board advertises a name and a value in a non-connectable advertisement, and
listens to those of the others, as in the BLE scenarios of
micropython-steami-sample and the Arduino sketches of the same names.

The BLE HCI Layer stack of the STM32WB55 cannot advertise and scan at once:
gap_scan() during an advertisement raises OSError -642, gap_advertise()
during a scan raises OSError -524 until _IRQ_SCAN_DONE. So when the program
both advertises and listens, Radio alternates in the background: it
advertises for a random 100 to 355 ms (one interval at least), stops, scans
for another random 100 to 355 ms, and advertises again on _IRQ_SCAN_DONE.
While another board sends a message, it only listens (3.6 s at most): an
advertising turn would miss a part of it, or take its middle for its end.
Both turns are short and drawn at random: with turns of nearly the same
length, two boards stay in step and miss each other for seconds (measured:
190 silences of more than 3 s an hour between two boards 40 cm apart). The switches run in the ble.irq handler
and in one-shot soft machine.Timer callbacks, both scheduled, never in a
hard interrupt: no call of the program blocks, except scan().

A soft timer callback already queued cannot be taken back by deinit(): as in
steami.buzzer, a callback checks that its timer is still the pending one.
"""

from random import getrandbits
from time import sleep_ms, ticks_add, ticks_diff, ticks_ms

import bluetooth
from machine import Timer
from micropython import const

# Not `from steami import radio_msg`: the lazy __getattr__ of the package
# raises before MicroPython tries the submodule.
import steami.radio_msg as radio_msg  # noqa: PLR0402
from steami.const import E_NO_MEMORY, E_NOT_ANSWERING, Status
from steami.handle import Handle

_IRQ_SCAN_RESULT = const(5)
_IRQ_SCAN_DONE = const(6)
_SCAN_RSP = const(4)  # advertising type of a scan response

# Advertising data types.
_AD_SHORT_NAME = const(0x08)
_AD_NAME = const(0x09)
_AD_MANUFACTURER = const(0xFF)

# A text in the manufacturer data: STX, then the text in UTF-8, padded with
# NUL to 3 bytes at least (1 and 2 bytes are the int8 and int16 frames).
_TEXT_MARKER = const(0x02)
_TEXT_MIN = const(3)
_FRAME_MAX = const(31)  # legacy advertising payload

# Advertising and listening in turn: each turn lasts _TURN_MS plus 0 to 255 ms.
_TURN_MS = const(100)
_TURN_BITS = const(8)
# Listening alone: scans chained, _LISTEN_MS plus 0 to 127 ms each.
_LISTEN_MS = const(300)
_JITTER_BITS = const(7)
_RETRY_MS = const(50)  # a start the stack refused is tried again after this
_LATE_MS = const(100)  # a timer this late lost its callback: the program kicks the phase
_STOP_MS = const(500)  # longest wait of _IRQ_SCAN_DONE after a stop or a scan
_SCAN_INTERVAL_US = const(30000)
_SCAN_WINDOW_US = const(30000)
_INTERVAL_MS = const(30)  # several advertisements in the shortest turn
_INTERVAL_MIN_MS = const(20)
_MAX_AGE_MS = const(3000)
_MAX_DEVICES = const(16)

# The kit's messages (radio_msg): a message goes out as numbered frames, each
# held _MSG_HOLD_MS (less and nothing gets through), _MSG_ROUNDS times over.
_MSG_HOLD_MS = const(200)
_MSG_ROUNDS = const(3)
_MSG_INTERVAL_MS = const(30)
_MSG_QUIET_MS = const(300)  # silence of the other boards required before a send
_MSG_WAIT_MAX_MS = const(3000)  # the wait for it ends there: the send goes out anyway
_MSG_LISTEN_MAX_MS = const(3600)  # listening without a break: the longest message
_MSG_MAX = const(128)  # bytes of body
_MSG_QUEUE = const(8)  # messages kept for receive()
_FRAME_QUEUE = const(16)  # raw kit frames kept for receive_frame()
_MSG_MIN = const(7)  # the shortest frame of a message: its header and an empty body

# The activity icons (show_activity): a band at the top of the screen.
_BAND_DIV = const(10)  # the band is the tenth of the screen height
_RX_SHOW_MS = const(500)  # then cleared this much later
_BLACK = (0, 0, 0)
_WHITE = (255, 255, 255)

# What the radio does.
_IDLE = const(0)
_ADVERTISING = const(1)
_LISTENING = const(2)
_STOPPING = const(3)  # gap_scan(None) sent, _IRQ_SCAN_DONE awaited

# Fields of a device of the table.
_NAME = const(0)
_RSSI = const(1)
_DATA = const(2)
_TICKS = const(3)
_NEW = const(4)

_CHIP = "STM32WB55"
_NOT_STARTED = (
    "the BLE radio of the STM32WB55 did not start. Install the BLE HCI Layer "
    "wireless stack: https://wiki.steami.cc/docs/software/preparer/pile-radio"
)
_NO_MEMORY = "not enough RAM for the BLE radio. Create the Screen before the radio in the program."


def _hex(addr):
    return ":".join("{:02x}".format(b) for b in addr)


def _turn_ms():
    return _TURN_MS + getrandbits(_TURN_BITS)


def _payload(value, size):
    # The manufacturer data of value: int8, int16 little-endian, or a text.
    if isinstance(value, str):
        data = bytes((_TEXT_MARKER,)) + value.encode()
        return data + bytes(_TEXT_MIN - len(data)) if len(data) < _TEXT_MIN else data
    v = round(value) if isinstance(value, float) else int(value)
    if size == 1:
        if not -128 <= v <= 127:
            raise ValueError("value {} does not fit in 1 byte (-128 to 127)".format(v))
        return bytes((v & 0xFF,))
    if size == 2:
        if not -32768 <= v <= 32767:
            raise ValueError("value {} does not fit in 2 bytes (-32768 to 32767)".format(v))
        return bytes((v & 0xFF, (v >> 8) & 0xFF))
    raise ValueError("size must be 1 or 2")


def _frame(name, value, size):
    # Complete name (0x09), then the manufacturer data (0xFF) without a
    # company ID: the frame of the scenarios.
    n = name.encode()
    out = bytes((len(n) + 1, _AD_NAME)) + n
    if value is not None:
        data = _payload(value, size)
        out += bytes((len(data) + 1, _AD_MANUFACTURER)) + data
    if len(out) > _FRAME_MAX:
        raise ValueError(
            "frame of {} bytes, {} at most: shorten the name or the text".format(
                len(out), _FRAME_MAX
            )
        )
    return out


def _fields(adv):
    # (name, manufacturer data) of a frame, each None when absent.
    name = data = None
    i = 0
    end = len(adv)
    while i + 1 < end:
        n = adv[i]
        if n == 0:
            break
        kind = adv[i + 1]
        if kind in (_AD_NAME, _AD_SHORT_NAME):
            try:
                name = bytes(adv[i + 2 : i + 1 + n]).decode()
            except ValueError:
                name = None
        elif kind == _AD_MANUFACTURER and data is None:
            data = bytes(adv[i + 2 : i + 1 + n])
        i += 1 + n
    return name, data


def _decode(data):
    # The value of a manufacturer data: int8, int16, text, or None.
    if data is None:
        return None
    n = len(data)
    if n == 1:
        return data[0] - 256 if data[0] > 127 else data[0]
    if n == 2:
        v = data[0] | data[1] << 8
        return v - 65536 if v > 32767 else v
    if n >= _TEXT_MIN and data[0] == _TEXT_MARKER:
        try:
            return data[1:].rstrip(b"\x00").decode()
        except ValueError:
            return None
    return None


class Radio(Handle):
    """BLE advertising between boards, on every release: send a name and a value, read others'.

    advertise() puts the name and a value (int8, int16 or text) in a
    non-connectable advertisement, the frame of the BLE scenarios and of
    their Arduino sketches. listen() keeps the latest frame of each board
    heard, which rssi(), value(), received() and devices() read. Calls never
    block, except scan(). Advertising and listening together alternate
    inside (0.2 to 0.7 s per cycle): a value takes a few cycles at most to
    reach another board.

    Creating it touches no hardware; begin(), or the first call that
    needs the radio, activates it. Without the BLE HCI Layer wireless stack
    (E10) or without RAM (E31), the calls do nothing. Radio takes ble.irq:
    a program uses Radio or aioble, not both, and one Radio object.
    """

    def __init__(self) -> None:
        Handle.__init__(self, None)  # no chip route: the radio is in the MCU
        self._ble = None
        self._mac = b""
        self._frame = None  # what the program advertises, or None
        self._listening = False
        self._listen_off = False  # the program called listen(False): no automatic listening
        self._listen_since = None  # ticks_ms when a message call started listening, until used
        self._interval_ms = _INTERVAL_MS
        self._max_age = _MAX_AGE_MS
        self._phase = _IDLE
        self._timer = None
        self._due = 0  # ticks_ms when the timer is due
        self._hold = False  # scan() or end() runs: the background waits
        self._done = False  # _IRQ_SCAN_DONE came
        self._table = {}  # {address: [name, rssi, data, ticks, new]}
        self._group = 0
        self._msgid = getrandbits(8)  # a rebooted board rarely repeats its last number
        self._sending = False
        self._last_msg = None  # ticks_ms of the last message frame of another board
        self._turn_since = 0  # ticks_ms when the last advertising turn ended
        self._queue = []  # (kind, name, value, sender) heard, oldest first
        self._sniffing = False
        self._frames = []  # (data, rssi) heard in sniff mode, oldest first
        self._reasm = radio_msg.Reassembler()
        self._screen = None  # show_activity(): where the icons go
        self._rx_pending = False  # a message came: draw its icon at the next call
        self._rx_shown = False  # the received icon is on the screen
        self._rx_due = 0  # ticks_ms when that icon goes

    def begin(self) -> bool:
        """Activate the radio. True when it runs. Idempotent."""
        if self._status != Status.NOT_STARTED:
            return self._status == Status.OK
        try:
            ble = bluetooth.BLE()
            if not ble.active(True):
                raise OSError("BLE not active")
            self._mac = bytes(ble.config("mac")[1])
            ble.irq(self._irq)
        except MemoryError:
            self._status = Status.NO_MEMORY
            self._report(E_NO_MEMORY, _NO_MEMORY)
            return False
        except OSError:
            self._status = Status.NOT_RESPONDING
            self._report(E_NOT_ANSWERING, _NOT_STARTED)
            return False
        self._ble = ble
        self._chip = _CHIP
        self._status = Status.OK
        return True

    def name(self) -> str:
        """Default name: "STeaMi-" and the last two bytes of the address, "" without radio."""
        if not self.begin():
            return ""
        return "STeaMi-{:02X}{:02X}".format(self._mac[-2], self._mac[-1])

    # --------------------------------------------------
    # Sending
    # --------------------------------------------------

    def advertise(
        self, name: str | None = None, value: float | str | None = None, size: "RadioValueSize" = 2
    ) -> None:
        """Advertise name (default name()) and value, until stop_advertising().

        value: an int (size=2: int16, -32768 to 32767; size=1: int8, -128
        to 127; a float is rounded), a text (26 bytes of UTF-8 minus the
        length of the name: 15 with the default name), or None for the name
        alone. Raises ValueError when it does not fit. Does not block. The
        same frame again changes nothing.
        """
        if not self.begin() or self._sniffing:
            return
        self._kick()
        frame = _frame(self.name() if name is None else name, value, size)
        if frame == self._frame:
            return
        self._frame = frame
        if self._phase == _ADVERTISING:
            # Change the frame in place; the phase keeps its end.
            # A late _expire may have started a scan: then the refusal is right.
            if not self._send() and self._phase == _ADVERTISING:
                self._phase = _IDLE
                self._arm(_RETRY_MS)
        elif self._phase == _IDLE:
            self._start()
        # Listening: the next advertising phase sends it.

    def set_interval(self, ms: int = _INTERVAL_MS) -> None:
        """Time between two advertisements, 20 ms at least (default 30 ms)."""
        if ms < _INTERVAL_MIN_MS:
            raise ValueError("interval of {} ms, 20 ms at least".format(ms))
        self._interval_ms = ms
        if self._phase == _ADVERTISING:
            self._send()

    def stop_advertising(self) -> None:
        """Stop advertising; listening goes on."""
        self._frame = None
        if self._phase == _ADVERTISING:
            self._timer_cancel()
            if self._phase == _ADVERTISING:  # _expire may have run before the cancel
                self._quiet()
                self._start()

    def set_group(self, group: int) -> None:
        """Group of the messages sent and received, 0 to 255 (default 0)."""
        if not isinstance(group, int) or not 0 <= group <= 255:
            raise ValueError("group is {}, 0 to 255 expected".format(group))
        self._group = group
        self._auto_listen()

    def send(self, text: str) -> bool:
        """Send a text of 128 bytes of UTF-8 at most, blocking until it is out.

        The kit's message: the radio listens first (it starts by itself, unless
        listen(False) was called), waits for a quiet air (up to 3 s more when
        it stays busy), then does not listen while it goes out (0.76 s up to
        22 bytes with the icon of show_activity(), then 0.6 s per 22 bytes
        more); advertising and listening resume as before.
        Raises ValueError when it is not a text or too long, before anything
        is sent. False without radio, while sniffing, or when the radio
        refused a part of the message: it did not go out whole.
        """
        return self._post(radio_msg.KIND_STRING, None, text)

    def send_value(self, name: str, value: float | str) -> bool:
        """Send a name and a value (int, float or text), blocking, as send().

        The name, a NUL byte and the value as text must fit in 128 bytes.
        """
        if isinstance(value, str):
            kind = radio_msg.KIND_TEXT
        elif isinstance(value, float):
            kind = radio_msg.KIND_FLOAT
        elif isinstance(value, bool):  # before int: True is sent as 1
            kind, value = radio_msg.KIND_INT, int(value)
        elif isinstance(value, int):
            kind = radio_msg.KIND_INT
        else:
            raise ValueError("value must be an int, a float or a text")
        return self._post(kind, name, value)

    def show_activity(self, screen: "Screen", on: bool = True) -> None:
        """Show the radio activity in a band at the top of screen (off by default).

        screen is a steami_screen Screen (or any object with its line(),
        circle(), rect(), arc() and show()). While a message goes out, an
        icon of waves to the right is drawn, and the band is cleared at
        the end. When a message is queued, an icon of waves to the left
        and a dot is drawn by the next receive() (or another reading call),
        and cleared by the first one 500 ms later. The band is the full
        width and the tenth of the height of the screen: nothing else is
        touched. on=False forgets the screen.
        """
        self._rx_pending = False
        self._rx_clear_now()  # an icon still shown goes from the old screen
        self._screen = screen if on else None

    def sending(self) -> bool:
        """True while send() or send_value() runs (seen from a callback)."""
        return self._sending

    # --------------------------------------------------
    # Receiving
    # --------------------------------------------------

    def receive(self) -> "tuple[RadioMessageKind, str | None, int | float | str, str] | None":
        """The oldest message heard, as (kind, name, value, sender), or None.

        kind is 0 for a text (name None), 1 for an int, 2 for a float, 3 for
        a text with a name. sender is "XXXX", the end of name() of the
        sender. Only the messages of the group (set_group) are kept: 8 at
        most, the oldest is lost beyond. The first call starts listening,
        unless listen(False) was called.
        """
        self._auto_listen()
        self._kick()
        return self._queue.pop(0) if self._queue else None

    def sniff(self, on: bool = True) -> None:
        """Raw listening for kit message frames of every group (on=True), or normal mode.

        While sniffing, the radio only listens (no advertising; advertise(),
        send() and send_value() do nothing) and queues every frame whose
        manufacturer data starts with the 0x03 marker of radio_msg, without
        deduplication; read them with receive_frame(). on=False returns to
        normal mode.
        """
        if not self.begin():
            return
        self._kick()
        on = bool(on)
        if on == self._sniffing:
            return
        self._sniffing = on
        if on:
            del self._frames[:]
            if self._phase == _ADVERTISING:
                self._timer_cancel()
                if self._phase == _ADVERTISING:
                    self._quiet()
                    self._start()
            elif self._phase == _IDLE:
                self._timer_cancel()
                self._start()
        elif self._phase == _IDLE:
            self._timer_cancel()
            self._start()

    def receive_frame(self) -> tuple[bytes, int] | None:
        """The oldest raw kit frame heard in sniff mode, as (data, rssi), or None.

        data is the raw manufacturer data bytes (starting with the 0x03 marker
        of radio_msg), rssi is the signal strength in dBm. Frames from every
        group are kept, without deduplication: 16 at most, the oldest is lost
        beyond.
        """
        self._kick()
        return self._frames.pop(0) if self._frames else None

    def listen(self, on: bool = True) -> None:
        """Listen in the background (on=True), or stop at the end of the running scan."""
        if not self.begin():
            return
        self._listening = bool(on)
        self._listen_off = not on
        if not on:
            if self._phase == _ADVERTISING:
                self._timer_cancel()  # advertise without a break
            return
        if self._phase == _IDLE:
            self._start()
        elif self._phase == _ADVERTISING and self._timer is None:
            self._arm(self._advertise_ms())

    def scan(self, duration_ms: int) -> int:
        """Listen for duration_ms, blocking; return the number of devices heard.

        Empties the table first, pauses advertising and listening, then
        resumes them. The devices heard count as heard at the end of the
        scan for set_max_age().
        """
        if duration_ms <= 0:
            raise ValueError("duration_ms must be > 0")
        if not self.begin():
            return 0
        self._hold = True
        try:
            self._halt()
            self._table.clear()
            self._done = False
            self._phase = _LISTENING
            try:
                self._ble.gap_scan(duration_ms, _SCAN_INTERVAL_US, _SCAN_WINDOW_US, True)
            except OSError:
                self._phase = _IDLE
                return 0
            self._wait_done(duration_ms + _STOP_MS)
            now = ticks_ms()
            for device in list(self._table.values()):
                device[_TICKS] = now
            return len(self._table)
        finally:
            self._hold = False
            self._start()

    def devices(self, prefix: str = "") -> list[str]:
        """Names heard within set_max_age(), strongest signal first, starting with prefix.

        A device without a name is listed by its address ("c0:01:02:03:04:05").
        The board itself is never listed.
        """
        self._kick()
        now = ticks_ms()
        found = [
            (d[_RSSI], d[_NAME] or _hex(a))
            for a, d in list(self._table.items())
            if ticks_diff(now, d[_TICKS]) <= self._max_age
        ]
        found.sort(key=lambda f: -f[0])
        return [n for _, n in found if n.startswith(prefix)]

    def rssi(self, name: str) -> int | None:
        """Signal strength (dBm) of the last frame of name, None when silent for max_age."""
        device = self._find(name)
        return None if device is None else device[_RSSI]

    def value(self, name: str) -> int | str | None:
        """Value of the last frame of name: int, text, or None (none, unknown, or silent)."""
        device = self._find(name)
        return None if device is None else _decode(device[_DATA])

    def received(self, name: str) -> bool:
        """True when a frame of name came since the previous call, as Buttons.was_pressed()."""
        self._kick()
        new = False
        for address, device in list(self._table.items()):
            if device[_NEW] and name in (device[_NAME], _hex(address)):
                device[_NEW] = False
                new = True
        return new

    def set_max_age(self, ms: float = _MAX_AGE_MS) -> None:
        """Age after which a silent board is forgotten by rssi(), value() and devices()."""
        self._max_age = ms

    def end(self) -> None:
        """Stop advertising and listening, give ble.irq back. The radio stays active."""
        if self._ble is None:
            return
        self._hold = True
        self._halt()
        self._rx_pending = False
        self._rx_clear_now()
        self._ble.irq(None)
        self._ble = None
        self._frame = None
        self._listening = False
        self._listen_off = False
        self._listen_since = None
        self._table.clear()
        del self._queue[:]
        self._reasm.reset()
        self._sniffing = False
        del self._frames[:]
        self._hold = False
        self._chip = None
        self._status = Status.NOT_STARTED

    # --------------------------------------------------
    # Background
    # --------------------------------------------------

    def _find(self, name):
        # The device called name (or with that address) heard last, within max_age.
        self._kick()
        now = ticks_ms()
        best = None
        for address, device in list(self._table.items()):
            if name in (device[_NAME], _hex(address)) and (
                best is None or ticks_diff(device[_TICKS], best[_TICKS]) > 0
            ):
                best = device
        if best is None or ticks_diff(now, best[_TICKS]) > self._max_age:
            return None
        return best

    def _auto_listen(self):
        # The message calls listen by themselves, like radio.on() of the
        # micro:bit, unless the program turned listening off on purpose.
        if not self._listening and not self._listen_off:
            self.listen()
            if self._listening:
                # nothing heard yet means nothing, not a quiet air: _wait_quiet
                # makes the first message listen for the quiet time at least
                self._listen_since = ticks_ms()

    def _post(self, kind, name, value):
        body = radio_msg.body_of(kind, name, value)
        if len(body) > _MSG_MAX:
            raise ValueError(
                "message of {} bytes, {} at most: shorten it".format(len(body), _MSG_MAX)
            )
        if not self.begin() or self._sniffing:
            return False
        self._auto_listen()
        sender = self._mac[-2] << 8 | self._mac[-1]
        msgid = self._msgid
        self._msgid = (msgid + 1) & 0xFF
        self._wait_quiet()
        data = radio_msg.encode(self._group, sender, msgid, kind, body)
        return self._transmit([bytes((len(d) + 1, _AD_MANUFACTURER)) + d for d in data])

    def _wait_quiet(self):
        # Listen before talking: a board hears nothing while it sends, so wait
        # until no other board has sent a message frame for _MSG_QUIET_MS
        # (at most _MSG_WAIT_MAX_MS). The background keeps listening meanwhile.
        start = ticks_ms()
        while ticks_diff(ticks_ms(), start) < _MSG_WAIT_MAX_MS:
            since = self._listen_since
            if since is not None:
                # listening has just started: listen for the quiet time at least
                if ticks_diff(ticks_ms(), since) < _MSG_QUIET_MS:
                    sleep_ms(10)
                    continue
                self._listen_since = None
            last = self._last_msg
            if last is None:
                return
            left = _MSG_QUIET_MS - ticks_diff(ticks_ms(), last)
            if left <= 0:
                self._last_msg = None  # quiet: forget it, ticks_ms() wraps
                return
            sleep_ms(min(left, 10))

    def _transmit(self, frames):
        # Pause the background like scan() does, advertise each frame for
        # _MSG_HOLD_MS, _MSG_ROUNDS times over, then give the hand back.
        # True when the stack took each frame once at least.
        held = self._hold
        self._hold = True
        self._sending = True
        self._rx_pending = False
        self._rx_shown = False
        try:
            self._icon(True)
            self._halt()
            deaf_since = ticks_ms()
            taken = 0  # bit i: the frame i went out
            for _ in range(_MSG_ROUNDS):
                for i, f in enumerate(frames):
                    try:
                        self._ble.gap_advertise(_MSG_INTERVAL_MS * 1000, f, connectable=False)
                        taken |= 1 << i
                    except OSError:
                        pass  # the stack refused this one: the next rounds repeat it
                    sleep_ms(_MSG_HOLD_MS)
            try:
                self._ble.gap_advertise(None)
            except OSError:
                pass
            # Nothing was heard meanwhile: this time does not make the others older.
            deaf = ticks_diff(ticks_ms(), deaf_since)
            for device in list(self._table.values()):
                device[_TICKS] = ticks_add(device[_TICKS], deaf)
        finally:
            self._sending = False
            self._hold = held
            self._start()
            self._icon_clear()
        return taken == (1 << len(frames)) - 1

    def _message(self, data):
        # A frame of a message: queue the message once it is complete. The
        # other groups are left out first: they would fill the reassembler.
        if data[1] != self._group:
            return
        done = self._reasm.feed(data, ticks_ms())
        if done is None:
            return
        _, sender, _, kind, body = done
        parsed = radio_msg.parse_body(kind, body)
        if parsed is None:
            return
        if len(self._queue) >= _MSG_QUEUE:
            del self._queue[0]
        self._queue.append((kind, parsed[0], parsed[1], "{:04X}".format(sender)))
        if self._screen is not None:
            self._rx_pending = True  # drawn by the next call of the program, not from the irq

    def _serve_activity(self):
        # The received icon is drawn and cleared by the calls of the program,
        # never by a timer: a callback can run in the middle of the program's
        # own drawing, or of its show().
        if self._rx_pending:
            self._rx_pending = False
            self._icon(False)
            # Even if the draw failed: part of the icon may be in the frame.
            self._rx_shown = True
            self._rx_due = ticks_add(ticks_ms(), _RX_SHOW_MS)
        elif self._rx_shown and ticks_diff(ticks_ms(), self._rx_due) >= 0:
            self._rx_clear_now()

    def _rx_clear_now(self):
        # Clear the band when the received icon is on it.
        if self._rx_shown:
            self._rx_shown = False
            self._icon_clear()

    def _icon(self, out):
        # Waves to the right (out), or to the left with a dot, in the band:
        # three, or the two that fit on 128 px. Best effort: a screen that fails
        # never breaks the radio.
        screen = self._screen
        if screen is None:
            return
        try:
            w = screen.width
            h = screen.height // _BAND_DIV
            unit = max(3, (h - 2) // 6)  # closer, the waves make a blot
            cy = h // 2
            cx = w // 2 + (-unit if out else unit)
            if not out:
                screen.circle(cx, cy, unit // 2, color=_WHITE, fill=True)
            for r in range(unit, min(3 * unit, cy) + 1, unit):
                screen.arc(cx, cy, r, 45 if out else 225, 90, _WHITE, 1)
            screen.show()
        except Exception:  # noqa: S110 (best effort: the radio must not depend on the screen)
            pass

    def _icon_clear(self):
        screen = self._screen
        if screen is None:
            return
        try:
            screen.rect(0, 0, screen.width, screen.height // _BAND_DIV, color=_BLACK, fill=True)
            screen.show()
        except Exception:  # noqa: S110 (best effort: the radio must not depend on the screen)
            pass

    def _advertise_ms(self):
        return max(_turn_ms(), self._interval_ms)

    def _listen_ms(self):
        if self._frame is not None and not self._sniffing:
            return _turn_ms()
        return _LISTEN_MS + getrandbits(_JITTER_BITS)

    def _send(self):
        # gap_advertise() of the frame; False when the stack refused it.
        try:
            self._ble.gap_advertise(self._interval_ms * 1000, self._frame, connectable=False)
        except OSError:
            return False
        return True

    def _quiet(self):
        try:
            self._ble.gap_advertise(None)
        except OSError:
            pass  # already stopped
        self._phase = _IDLE

    def _start(self):
        # From idle, start what the program asks for: sniff (listen only),
        # advertise (with a switch to listening when it listens too), or listen.
        if self._phase != _IDLE or self._hold or self._ble is None:
            return
        if self._sniffing:
            self._listen()
        elif self._frame is not None and not self._hearing():
            if not self._send():
                self._arm(_RETRY_MS)
                return
            self._phase = _ADVERTISING
            if self._listening:
                self._arm(self._advertise_ms())
        elif self._listening:
            self._listen()

    def _hearing(self):
        # True while another board sends a message: advertising now would make
        # this board deaf to the next frames, and to the end of the message,
        # which _wait_quiet() needs. Bounded, or a talkative room would silence it.
        last = self._last_msg
        if last is None or not self._listening:
            return False
        now = ticks_ms()
        return (
            0 <= ticks_diff(now, last) < _MSG_QUIET_MS
            and 0 <= ticks_diff(now, self._turn_since) < _MSG_LISTEN_MAX_MS
        )

    def _listen(self):
        self._phase = _LISTENING
        try:
            self._ble.gap_scan(self._listen_ms(), _SCAN_INTERVAL_US, _SCAN_WINDOW_US, True)
        except OSError:
            self._phase = _IDLE
            self._arm(_RETRY_MS)

    def _arm(self, ms):
        self._timer_cancel()
        self._due = ticks_add(ticks_ms(), ms)
        self._timer = Timer(-1, mode=Timer.ONE_SHOT, period=ms, callback=self._expire)

    def _kick(self):
        # A soft callback the scheduler dropped leaves the phase stuck: run it late.
        t = self._timer
        if t is not None and ticks_diff(ticks_ms(), self._due) > _LATE_MS:
            self._expire(t)
        self._serve_activity()

    def _timer_cancel(self):
        t = self._timer
        self._timer = None
        if t is not None:
            t.deinit()

    def _expire(self, t):
        if t is not self._timer:
            return  # a cancelled timer whose callback was already queued
        self._timer = None
        if self._hold:
            return
        if self._phase == _ADVERTISING:
            if self._listening:
                self._quiet()
                self._turn_since = ticks_ms()
                self._listen()
        elif self._phase == _IDLE:
            self._start()  # a start the stack refused

    def _halt(self):
        # Stop advertising or scanning now; wait for _IRQ_SCAN_DONE of a
        # scan (bounded). _hold keeps the background from starting again.
        self._timer_cancel()
        if self._phase == _ADVERTISING:
            self._quiet()
        elif self._phase == _LISTENING:
            self._done = False
            self._phase = _STOPPING
            try:
                self._ble.gap_scan(None)
            except OSError:
                pass
            self._wait_done(_STOP_MS)
        self._phase = _IDLE

    def _wait_done(self, timeout_ms):
        start = ticks_ms()
        while not self._done and ticks_diff(ticks_ms(), start) < timeout_ms:
            sleep_ms(5)
        if not self._done:
            try:
                self._ble.gap_scan(None)  # the stack said nothing: make sure it stopped
            except OSError:
                pass
        self._phase = _IDLE

    def _irq(self, event, data):
        if event == _IRQ_SCAN_RESULT:
            self._heard(data)
        elif event == _IRQ_SCAN_DONE:
            self._done = True
            if self._phase in (_LISTENING, _STOPPING):
                self._phase = _IDLE
                self._start()

    def _heard(self, data):
        # The stack reuses addr and adv after the handler: copy what is kept.
        _, addr, adv_type, rssi, adv = data
        key = bytes(addr)
        if key == self._mac:
            return
        name, payload = _fields(adv)
        if self._sniffing:
            if payload is not None and len(payload) >= _MSG_MIN and payload[0] == radio_msg.MARKER:
                if len(self._frames) >= _FRAME_QUEUE:
                    del self._frames[0]
                self._frames.append((payload, rssi))
            return
        # A message frame (marker, then 6 bytes of header) is no state frame:
        # the 1 and 2 bytes of a value, or 0x02 of a text, never look like it.
        if payload is not None and len(payload) >= _MSG_MIN and payload[0] == radio_msg.MARKER:
            now = ticks_ms()
            self._last_msg = now
            device = self._table.get(key)
            if device is not None:  # a board that sends a message is still there
                device[_RSSI] = rssi
                device[_TICKS] = now
            self._message(payload)
            return
        now = ticks_ms()
        table = self._table
        device = table.get(key)
        if device is None:
            if len(table) >= _MAX_DEVICES:
                self._forget_one(now)
            device = table[key] = [None, rssi, None, now, True]
        if name is not None:
            device[_NAME] = name
        if adv_type != _SCAN_RSP or payload is not None:
            device[_DATA] = payload
        device[_RSSI] = rssi
        device[_TICKS] = now
        device[_NEW] = True

    def _forget_one(self, now):
        # Drop the device heard first, an unnamed one when there is one.
        oldest = None
        rank = None
        for address, device in self._table.items():
            r = (device[_NAME] is not None, -ticks_diff(now, device[_TICKS]))
            if rank is None or r < rank:
                oldest, rank = address, r
        del self._table[oldest]
