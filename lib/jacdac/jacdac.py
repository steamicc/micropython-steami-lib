# Jacdac client: the kit modules on the Jacdac connector of the board.
# Frames, bus, and the Service and Module bases; each module class lives in
# its own file (jacdac_<module>.py), loaded on first use. The line itself is
# behind a port, the only file that knows the board (jacdac_port_<board>.py).
import sys
from time import sleep_ms, sleep_us, ticks_diff, ticks_ms, ticks_us

from micropython import const

CMD_FLAG = const(0x01)
_ACK_FLAG = const(0x02)
_CLASS_FLAG = const(0x04)
_VNEXT_FLAG = const(0x80)
CONTROL = const(0)
_BROADCAST = const(0x3D)
_ACK_INDEX = const(0x3F)
_INDEX_MASK = const(0x3F)
_GET = const(0x1000)
_SET = const(0x2000)
NAN = float("nan")
_POWER = const(0x1FA4C95A)
DISCOVERY_MS = const(600)  # KittenBot modules ignore the announce request (bench)
GONE_MS = const(2000)
_SILENT_MS = const(1400)  # under GONE_MS - 500: see Module._bind()
_MARK = b"\xaa\xaa\xaa\xaa"  # broadcast mark of the device id (jacdac-c)
_FRAME_MAX = const(252)
_CHECK_MS = const(200)
_FRESH_MS = const(50)  # a get reuses a younger reply: 20 GET/s per register at most
_ANNOUNCE_MS = const(500)
_TICK_MS = const(50)  # background poll period: 4.9 % CPU with 6 modules (20 ms: 5.6 %)
_APART_US = const(1000)  # between the end of a frame and the start of the next one
_TRIES = const(10)  # looks at the line before a frame, each up to 1 ms apart
_AGAIN_MS = const(2000)  # between two replays to one module: one that restarts on them
_AGAIN_MAX = const(3)  # replays in a row with no acknowledged write: then a call is awaited
_SETTLED_MS = const(50)  # after the announce of a restart: the module may not listen yet
# What the bus keeps of a service to write it again (Bus._plays), by index:
_DUE = const(0)  # the slots to send, one bit each; negative: all of them, after a restart
_BEGUN = const(1)  # a replay is under way: its frames follow each other
_SINCE = const(2)  # ticks_ms the wait counts from: no time to come is kept (wrap of the ticks)
_WAIT = const(3)  # ms after _SINCE before which no replay begins
_COMMANDS = const(4)  # Service._AGAIN
_CLASS = const(5)  # of the service: nothing goes to another one at the same index
_ROW = const(6)  # replays begun since the last call whose whole list was acknowledged
_OPEN = const(7)  # the slots the program wrote last without an acknowledgement, one bit each
_SOON = const(8)  # ticks_ms of the last write not acknowledged: written again 50 ms later
_SLOTS = const(9)  # then the payload of each command, None when not written
# A module sends an event at 0, 20 and 120 ms (kit, bench of 2026-12-23). The time of
# a copy is the time it is read: 50 ms later at most with the background poll, 100 ms
# in choose(), which reads the last copy 220 ms after the first. 400 ms leaves 280 ms
# to read it, for a program that holds the board meanwhile (a screen, a long call).
_COPIES_MS = const(400)
_SENT_MS = const(200)  # after an event, none of its copies is still to be sent

# sys.platform -> name of the port. Any other platform gets the port of the STeaMi,
# which also runs in the simulator of the editor ("webassembly").
_PORTS = {"microbit": "microbit"}
_port = __import__("jacdac_port_" + _PORTS.get(sys.platform, "stm32wb"))


def _say(who, detail, code):
    print("[STeaMi] {}: {} ({})".format(who, detail, code))  # noqa: T201 (coded messages)


def pack_frame(
    device_id: bytes,
    flags: int,
    service_index: int,
    command: int,
    payload: bytes | bytearray = b"",
) -> bytes:
    n = len(payload)
    pad = -n % 4
    body = (
        bytes((4 + n + pad, flags))
        + device_id
        + bytes((n, service_index, command & 0xFF, command >> 8))
        + payload
        + bytes(pad)
    )
    c = _port.crc16(body, 0, len(body))
    return bytes((c & 0xFF, c >> 8)) + body


def iter_packets(buf: bytes | bytearray, start: int, end: int) -> "JacdacPackets":
    flags = buf[start + 3]
    device_id = bytes(buf[start + 4 : start + 12])
    p = start + 12
    # A packet that passes the end of its frame ends it: it would carry the bytes
    # of an earlier frame (as jacdac-ts does; the packets before it are good).
    while p < end and p + 4 + (n := buf[p]) <= end:
        yield (
            flags,
            device_id,
            buf[p + 1],
            buf[p + 2] | buf[p + 3] << 8,
            bytes(buf[p + 4 : p + 4 + n]),
        )
        p += (4 + n + 3) & ~3


class Device:
    def __init__(self, device_id: bytes) -> None:
        self.id = device_id
        self.services = ()
        self.restarts = 0
        self.seen = 0
        self.raw = b""  # last announce payload
        self.mute = False  # a get or set got no answer since the last announce

    def index_of(self, service_class: int) -> int:
        for i, c in enumerate(self.services):
            if c == service_class:
                return i + 1
        return -1


class Bus:
    def __init__(self, port: "JacdacPort") -> None:
        self._port = port
        self._buf = bytearray(_FRAME_MAX)  # the frame being handled
        self._devices = {}
        self._handlers = {}  # (device id, service index) -> {owner: handler(code, payload)}
        self._counters = {}  # (device id, service index) -> (last event command, ticks_ms)
        self._wanted = None  # (device id, service index, command) of the pending get
        self._reply = None
        self._ack = None  # (device id, crc) of the pending acked set
        self._acked = False
        self._holders = {}  # (module class, number) -> id of the device kept for its objects
        self._busy = False
        self._checked = ticks_ms()  # last look for devices gone
        self._read = self._checked  # what was sent before has been handled
        self._kept = {}  # (device id, service index, register) -> (ticks_ms, reply)
        self._ended = ticks_us() - _APART_US  # end of the last frame sent
        # What a module that restarts gets again, by itself and in the order written:
        # (device id, service index) -> a list, see _DUE. One per service, not per object.
        self._plays = {}
        self._last = {}  # same key -> the object that asked its image or its angle last

    # -- sending
    def _write(self, frame, background=False):
        # Real modules restart when a frame starts less than 1 ms after the end
        # of another one (bench of 2026-12-27, issue #917). So: wait for the
        # line to be free, then for 1 ms since the last frame sent, then look again,
        # a module may have started a frame meanwhile. The port looks once more
        # as it sends, and may refuse. A limited number of times, then the frame
        # is forced: a line that never rests must not hold it.
        busy = self._busy
        self._busy = True  # the background callback may run from here on
        try:
            for _ in range(_TRIES):
                if not busy:
                    self._poll()
                if self._port.busy():  # a frame being received, or one a handler cannot read
                    sleep_us(100)
                    continue
                wait = _APART_US - ticks_diff(ticks_us(), self._ended)
                if 0 < wait <= _APART_US:  # two ticks far apart: anything
                    sleep_us(wait)
                elif self._port.send(frame, background) is not False:
                    return
                else:  # the port saw the line move: nothing was sent
                    sleep_us(100)
            self._port.send(frame, background, True)
        finally:
            self._ended = ticks_us()
            self._busy = busy

    def send(
        self,
        device_id: bytes,
        service_index: int,
        command: int,
        payload: bytes | bytearray = b"",
        flags: int = CMD_FLAG,
    ) -> None:
        self._write(pack_frame(device_id, flags, service_index, command, payload))

    def broadcast(
        self, service_class: int, command: int, payload: bytes | bytearray = b""
    ) -> None:
        device_id = service_class.to_bytes(4, "little") + _MARK
        self._write(pack_frame(device_id, CMD_FLAG | _CLASS_FLAG, _BROADCAST, command, payload))

    def command(
        self, device: "Device", service_index: int, command: int, payload: bytes | bytearray = b""
    ) -> None:
        self.send(device.id, service_index, command, payload)

    def _wait(self, timeout_ms, done):
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < timeout_ms:
            self.poll()
            if done():
                return True
            sleep_ms(1)
        return False

    def get(
        self,
        device: "Device",
        service_index: int,
        reg: int,
        timeout_ms: int = 30,
        retries: int = 2,
    ) -> bytes | None:
        # Board frames make KittenBot modules restart, more with the rate: a
        # reading loop reuses a reply younger than _FRESH_MS (negative: days old).
        key = (device.id, service_index, reg)
        kept = self._kept.get(key)
        if kept is not None and 0 <= ticks_diff(ticks_ms(), kept[0]) < _FRESH_MS:
            return kept[1]
        if self._busy:  # in an event handler: the bus cannot read the answer
            return None
        device = self._devices.get(device.id, device)  # one made before a restart stays mute
        self._wanted = (device.id, service_index, _GET | reg)
        try:
            for _ in range(1 if device.mute else retries + 1):  # mute: probably unplugged
                self._reply = None
                self.send(device.id, service_index, _GET | reg)
                if self._wait(timeout_ms, lambda: self._reply is not None):
                    self._kept[key] = (ticks_ms(), self._reply)
                    return self._reply
            device.mute = True
            return None
        finally:
            self._wanted = None

    def set(
        self,
        device: "Device",
        service_index: int,
        reg: int,
        payload: bytes | bytearray,
        timeout_ms: int = 30,
        retries: int = 2,
        kind: int = _SET,
        again: "Service | None" = None,
    ) -> bool:
        """`again`: the service, when a module that restarts gets this write again."""
        self._kept.pop((device.id, service_index, reg), None)  # the value changes
        frame = pack_frame(device.id, CMD_FLAG | _ACK_FLAG, service_index, kind | reg, payload)
        play = None
        device = self._devices.get(device.id, device)
        if again and kind | reg in again._AGAIN:
            key = (device.id, service_index)
            # The module as it is now: one that restarted since the service was made
            # is written to (the cap of a ring, when the budget is shared again).
            device = self._there(key, again.CLASS)
            play = self._plays.get(key)
            if play and play[_COMMANDS] != again._AGAIN:
                play = None  # of another service that was there before
            if device and play is None:
                play = [0, False, 0, 0, again._AGAIN, again.CLASS, 0, 0, 0]
                play += [None] * len(again._AGAIN)
                self._plays[key] = play
            if play:
                slot = _SLOTS + again._AGAIN.index(kind | reg)
                # Even without an answer, or without the module: the last value asked.
                play[slot] = payload
                play[_OPEN] |= 1 << slot - _SLOTS
            if not device:  # gone, or another service there: kept for its return, not sent
                return False
        ack = self._ack  # of the set in progress, for one called by an event handler
        self._ack = (device.id, frame[0] | frame[1] << 8)
        try:
            for _ in range(1 if device.mute else retries + 1):
                self._acked = False
                self._write(frame)
                if self._wait(timeout_ms, lambda: self._acked):
                    if play:
                        play[_DUE] &= ~(1 << slot - _SLOTS)  # the module has it: not sent again
                        play[_OPEN] &= ~(1 << slot - _SLOTS)
                        last = _SLOTS + again._AGAIN.index(None)
                        for i in range(_SLOTS, len(play)):
                            if play[i] is None:
                                if i > last:  # no image, no angle or no power yet
                                    break
                            elif play[_DUE] >> i - _SLOTS & 1:
                                break
                        else:  # and it has the whole list, acknowledged: it listens
                            if not play[_OPEN]:
                                play[_ROW] = 0
                    return True
            device.mute = True
            if play:
                if again._AGAIN[0]:
                    # Maybe lost: all goes again in the background, in order (the cap
                    # before the image), 50 ms from now. The replay of a restart that
                    # waits keeps its time, and the 2 s after one hold the next restart.
                    play[_DUE] |= (1 << len(again._AGAIN)) - 1
                    play[_SOON] = ticks_ms()
                else:
                    # A servo: never by itself what its module did not acknowledge.
                    # Without its angle the power does not leave: the output stays off.
                    play[slot] = None
            return False
        finally:
            self._ack = ack

    def _there(self, key, service_class):
        """The device of the key (device id, service index), if that service is still its."""
        device = self._devices.get(key[0])
        if device and device.services[key[1] - 1 : key[1]] == (service_class,):
            return device
        return None

    def _replay(self, now):
        # One frame, the next of a module that restarted, or that did not acknowledge
        # a write of the program. Not acknowledged: nothing waits in the background.
        # A replay begins 50 ms after the restart was read at the earliest, and 2 s
        # after the last frame replayed for a restart, also when the module restarts
        # meanwhile: then it gets the whole of it, later. One that restarts because
        # of them (an overload) must not do so without end: three in a row.
        for key in self._plays:
            play = self._plays[key]
            # A time kept for days, past the range of the ticks, holds for 2 s at most.
            due = play[_DUE]
            if due > 0:  # a write not acknowledged, and no restart
                due = not 0 <= ticks_diff(now, play[_SOON]) < _SETTLED_MS
            elif due:
                due = not 0 <= ticks_diff(now, play[_SINCE]) < play[_WAIT]
            if play[_DUE] and (play[_BEGUN] or due):
                if not self._there(key, play[_CLASS]):
                    del self._plays[key]  # unplugged, or another module: its next call writes
                    return
                sent = True  # the command before: what follows None goes after it only
                follows = False
                for slot, command in enumerate(play[_COMMANDS]):
                    if command is None:
                        follows = True
                        continue
                    payload = play[_SLOTS + slot]
                    if follows and not (sent and payload is not None):
                        break  # no pixels without the cap, no power without the angle
                    sent = payload is not None
                    if sent and play[_DUE] >> slot & 1:
                        if not play[_BEGUN]:
                            if play[_ROW] >= _AGAIN_MAX:
                                break
                            play[_BEGUN] = True
                            play[_ROW] += 1
                        if play[_DUE] < 0:  # a restart, maybe caused by these frames
                            play[_SINCE] = now
                            play[_WAIT] = _AGAIN_MS
                        # Taken off first: a frame that fails is not sent for ever.
                        play[_DUE] &= ~(1 << slot)
                        self._write(pack_frame(key[0], CMD_FLAG, key[1], command, payload), True)
                        return
                play[_DUE] = 0
                play[_BEGUN] = False

    def subscribe(
        self,
        device_id: bytes,
        service_index: int,
        handler: "JacdacEventCallback",
        owner: object = None,
    ) -> None:
        """Hand the events of a service to `handler`, with those who hear it already.

        The bus cannot read inside a handler: get() gives None there, unless its reply is kept,
        and set() writes without an acknowledgement.

        `owner` is the object the handler is a method of: it subscribes once, and must
        take the attributes `_idle` and `_configured` (no `__slots__`). No object
        tells that it is dropped, and the board must not keep those made in a loop. So
        when a new owner comes to four listeners or more, those that made no call since
        the last time are taken away, and the others are marked: a call takes the mark
        off. The mark `_idle` is the new owner, which may come to several services of
        one object. Eight listeners at most. An owner taken away though still in use
        (`_configured` set to False) subscribes again at its next call. A handler
        without owner stays until it is unsubscribed.
        """
        heard = self._handlers.setdefault((device_id, service_index), {})
        owner = owner or handler
        if len(heard) > 3 and owner not in heard:
            for who in list(heard):
                if who is not heard[who]:  # an object: a function takes no mark
                    if getattr(who, "_idle", False) not in (False, owner) or len(heard) > 7:
                        del heard[who]
                        who._configured = False
                    who._idle = owner  # by whom: an object may listen to several services
        heard[owner] = handler

    def unsubscribe(
        self, device_id: bytes, service_index: int, who: object, late: bool = False
    ) -> None:
        """Take away what `who` subscribed: an owner, or a handler without owner.

        `late`: the next listener must not hear the late copies of the last event.
        """
        key = (device_id, service_index)
        heard = self._handlers.get(key, {})
        heard.pop(who, None)
        if not heard:  # the last one: the event counter goes too
            self._handlers.pop(key, None)
            last = self._counters.pop(key, None)
            if late and last:  # kept as after a restart: only its copies are dropped
                self._counters[key] = (last[0] & 0x7FFF, last[1])

    def start(self) -> None:
        self.broadcast(CONTROL, 0x0000)
        t0 = ticks_ms()
        while ticks_diff(ticks_ms(), t0) < DISCOVERY_MS:
            self.poll()
            sleep_ms(5)

    # -- receiving
    def poll(self) -> None:
        if self._busy:  # the background callback ran inside a foreground poll
            return
        self._busy = True
        try:
            self._poll()
        finally:
            self._busy = False

    def _poll(self):
        # Few locals: see BytePort.poll().
        while n := self._port.poll(self._buf):
            for packet in iter_packets(self._buf, 0, n):
                self._packet(*packet)
        self._read = n = ticks_ms()
        if ticks_diff(n, self._checked) >= _CHECK_MS:  # after reading: fresh announces
            self._checked = n
            self._forget(n)

    def _packet(self, flags, device_id, service_index, command, payload):
        # A command: the board's own echo, or between other devices. The identifier
        # is a service class: no device sent a report. vNext: another layout (jacdac-c).
        if flags & (CMD_FLAG | _CLASS_FLAG | _VNEXT_FLAG):
            return
        service_index &= _INDEX_MASK  # the two high bits are reserved (jacdac-ts)
        if service_index == CONTROL and command == 0x0000:
            if len(payload) > 4:  # no service: a brain, or the board's own echo
                self._announce(device_id, payload)
        elif service_index == _ACK_INDEX:
            if self._ack == (device_id, command):
                self._acked = True
        elif command & 0x8000:
            key = (device_id, service_index)
            last = self._counters.get(key)
            if last and ticks_diff(self._read, last[1]) > _SENT_MS:
                # Sent since the read before, too late for a copy: new, whatever its
                # counter. A module that restarted counts from 1 again before its
                # announce (issue #973).
                last = None
            if last and last[0] < 0x8000:
                # Counted from 1 again since a restart, or kept by a release(): any
                # event is new, but the late copies of the last one heard (same counter,
                # same code), which leave up to 120 ms after it (issue #918).
                if (
                    command ^ 0x8000 == last[0]
                    and 0 <= ticks_diff(ticks_ms(), last[1]) < _COPIES_MS
                ):
                    return
                last = None
            # A repeat, or a late repeat of an older event (counter behind): dropped.
            if key in self._handlers and (
                last is None or 0 < ((command >> 8) - (last[0] >> 8)) & 0x7F < 64
            ):
                self._counters[key] = (command, ticks_ms())
                for handler in self._handlers[key].values():
                    handler(command & 0xFF, payload)
        elif self._wanted == (device_id, service_index, command):
            self._reply = payload

    def _announce(self, device_id, payload):
        device = self._devices.get(device_id)
        restarts = payload[0] & 0x0F  # climbs to 15 after a reset, then stays
        # New, or reset: configure again. The counter climbs at every announce: below 15,
        # the same one again is a second restart (issue #879).
        if device is None or (restarts <= device.restarts and restarts < 15):
            device = self._devices[device_id] = Device(device_id)
            for key in list(self._kept):  # registers reset
                if key[0] == device_id:
                    del self._kept[key]
            for key in self._counters:  # events counted from 1 again: marked by the bit 15 off
                if key[0] == device_id:
                    last = self._counters[key]
                    self._counters[key] = (last[0] & 0x7FFF, last[1])
            now = ticks_ms()
            for key in self._plays:  # all it was written goes again, from the first one
                if key[0] == device_id:
                    play = self._plays[key]
                    play[_DUE] = -1
                    play[_BEGUN] = False
                    # 50 ms at least, or what is left of the 2 s.
                    if not _SETTLED_MS < play[_WAIT] - ticks_diff(now, play[_SINCE]) <= _AGAIN_MS:
                        play[_SINCE] = now
                        play[_WAIT] = _SETTLED_MS
        device.restarts = restarts
        if payload != device.raw:
            device.raw = payload
            device.services = tuple(
                payload[i] | payload[i + 1] << 8 | payload[i + 2] << 16 | payload[i + 3] << 24
                for i in range(4, len(payload) - 3, 4)
            )
        device.seen = ticks_ms()
        device.mute = False

    def _forget(self, now):
        while True:  # no list built when nothing is gone
            for device_id in self._devices:
                if ticks_diff(now, self._devices[device_id].seen) > GONE_MS:
                    break
            else:
                return
            del self._devices[device_id]  # its holder keeps it: plugged back, it is its again

    def devices(self) -> "list[Device]":
        return sorted(self._devices.values(), key=lambda d: d.id)

    # -- binding modules
    def _free(self, device):
        # A module that came back as another kind is free for this kind. Its holder
        # stays, as for one unplugged: with its first firmware again, it is its again.
        for key in self._holders:
            if self._holders[key] == device.id and key[0]._match(key[0], device):
                return False
        return True

    def claim(self, module: "Module") -> "Device | None":
        """The device the number of `module` holds, a free one of its kind, or None."""
        key = (type(module), module._number)
        pick = self._devices.get(self._holders.get(key))  # one lookup: _forget may run in between
        if pick is None or not module._match(pick):
            pick = None  # unplugged, or not of the kind any more: kept, unless a free one is taken
            candidates = []
            free = []
            for d in self.devices():  # loops, here and below: a comprehension costs more bytes
                if module._match(d):
                    candidates.append(d)
                    if self._free(d):
                        free.append(d)
            lost = module._bound_once
            if free and (lost or 0 <= key[1] < len(candidates)):  # chosen and released: none
                pick = free[0]  # lost, or its own one is held: any free one
                if not lost and candidates[key[1]] in free:
                    pick = candidates[key[1]]
                if module._device in free:  # given back by another object of the number
                    pick = module._device
                self._holders[key] = pick.id  # the only one of the key: the old module is free
        return pick

    def ignored(self, module: "Module") -> int:
        """How many modules of the kind of `module` no object holds."""
        n = 0
        for d in self._devices.values():
            if module._match(d) and self._free(d):
                n += 1
        return n


_bus = None


def get_bus() -> "Bus":
    global _bus
    if _bus is None:
        port = _port.Port()
        port.start()
        bus = Bus(port)
        bus.start()
        _start_background(bus)
        _bus = bus  # once it runs: after a Ctrl-C meanwhile, the next call starts again
    return _bus


def _start_background(bus):
    board = bus._port.device_id()
    restarts = 0
    announced = ticks_ms() - _ANNOUNCE_MS

    def scheduled():
        nonlocal restarts, announced
        bus.poll()
        # Modules that hear no client announce for 2 s act as if no brain were
        # connected: slow status LED, and more restarts (issue #847). Not in a
        # frame, nor while an answer is awaited: the next tick will do.
        now = ticks_ms()
        if bus._busy or bus._wanted or bus._ack:
            return
        if ticks_diff(now, announced) >= _ANNOUNCE_MS:
            announced = now
            restarts = min(restarts + 1, 15)
            # Client, frames, broadcast and acks; then one packet sent.
            bus._write(pack_frame(board, 0, CONTROL, 0x0000, bytes((restarts, 0x0F, 1, 0))), True)
        else:  # one frame per tick: the announce, or what a restarted module lost
            bus._replay(now)

    bus._port.background(scheduled, _TICK_MS)


class Service:
    CLASS = 0
    # The commands written again to a module that restarted, in this order. Right
    # after None: what the program asked last (an image, an angle), that _lose()
    # forgets. A command after None is never written without the one before it.
    # A write of the program that is not acknowledged goes again in the background
    # too, with the whole list. Not when the list begins with None (a servo): then
    # the bus forgets it, and nothing moves before the next call.
    _AGAIN = ()

    def __init__(self, bus: "Bus", device: "Device", index: int) -> None:
        self._bus = bus
        self._device = device
        self._index = index

    def get(self, reg: int) -> bytes | None:
        return self._bus.get(self._device, self._index, reg)

    def set(self, reg: int, payload: bytes | bytearray, kind: int = _SET) -> bool:
        return self._bus.set(self._device, self._index, reg, payload, kind=kind, again=self)

    def _was(self, command, payload):
        """What was asked last for a command kept of the module, by any object; else `payload`."""
        play = self._bus._plays.get((self._device.id, self._index))
        if play and play[_COMMANDS] == self._AGAIN:
            return play[_SLOTS + self._AGAIN.index(command)] or payload
        return payload

    def _lose(self, whole=False):
        """Not written again by itself: what the program asked last, or all of it."""
        plays = self._bus._plays
        key = (self._device.id, self._index)
        if whole:
            self._AGAIN = ()  # and nothing this service writes from now on is kept
        play = plays.get(key)
        if play and play[_CLASS] == self.CLASS:  # not of the kind the module became
            slot = _SLOTS + 1 + play[_COMMANDS].index(None)
            if whole:
                plays.pop(key, None)  # the background may have taken it off
            elif slot < len(play):  # a sensor keeps nothing after None
                play[slot] = None

    def command(self, command: int, payload: bytes | bytearray = b"") -> None:
        self._bus.command(self._device, self._index, command, payload)


class Module:
    _SERVICES = ()
    _EXCLUDES = ()
    _NAME = "module"
    # Needs more current than the connector of the board gives: a chain with a Power module.
    _HUNGRY = False
    _asked = None  # what the program asked last and a restart loses: an image, an angle

    def __init__(self, number: int = 0) -> None:
        self._number = number
        self._device = None
        self._configured = False
        self._services = []
        self._bound_once = False
        self._said = False

    def _match(self, device):
        for service in self._SERVICES:
            if device.index_of(service.CLASS) < 0:
                return False
        return all(c not in device.services for c in self._EXCLUDES)

    def _bind(self):
        self._idle = False  # in use: see Bus.subscribe()
        bus = get_bus()
        bus.poll()
        device = bus.claim(self)
        if device is None:
            if self._device is not None:
                self._device = None
                self._unbound()
            if not self._said:
                self._said = True
                detail = "not on the Jacdac bus"
                # No announce of any module for a while: a chain that goes off is
                # forgotten one module after the other, up to 500 ms apart.
                if self._HUNGRY and not any(
                    ticks_diff(ticks_ms(), d.seen) < _SILENT_MS for d in bus.devices()
                ):
                    detail += ", nor any module: check the charger of the Power module"
                _say(self._NAME, detail, "J01")
            return False
        if device is not self._device:  # a new Device object after a reset too
            for service in self._services:  # of the last module: no object for it now
                if service._device.id != device.id:
                    service._lose(True)
            moved = self._device is not None and device.id != self._device.id
            self._device = device
            self._services = [s(bus, device, device.index_of(s.CLASS)) for s in self._SERVICES]
            self._said = False
            if not self._bound_once or moved:
                self._tell_ignored(bus)
                # Four services: the Breakout Board (three servos, a relay), with its own supply.
                if (
                    self._HUNGRY
                    and len(device.services) < 4
                    and not any(_POWER in d.services for d in bus.devices())
                ):
                    _say(self._NAME, "plug in the Jacdac Power module", "J05")
            self._bound_once = True
            self._configured = False
        if not self._configured:  # until a whole configuration got its answers
            self._configured = self._configure() is not False
        return True

    def _tell_ignored(self, bus):
        ignored = bus.ignored(self)
        if ignored:
            detail = "{} on the bus, using {}...; {}({}) for another".format(
                ignored + 1,
                self._device.id.hex()[:8],
                type(self).__name__,
                1 if self._number == 0 else 0,
            )
            _say(self._NAME, detail, "J02")

    def _configure(self):
        pass

    def _unbound(self, forget=False):
        pass

    def release(self) -> None:
        """Give the module back: free at once, and nothing it told is kept."""
        if self._bound_once:  # it took a module once: maybe unplugged, still held
            get_bus()._holders.pop((type(self), self._number), None)
        self._device = None
        self._bound_once = False  # a number binds as a new object, a chosen one never
        self._lose(True)

    def _ask(self, asked=None):
        """Keep the image or the angle the program asks, and tell the one to write again.

        One per service: None once another object asked its own on it since. This
        object forgets its own then, and never writes it back over the other one.
        """
        last = get_bus()._last
        key = (self._device.id, self._services[0]._index)
        if asked is not None:
            last[key] = self
            self._asked = asked
        elif last.get(key, self) is not self:
            self._asked = None
        return self._asked

    def _lose(self, whole=False):
        """Forget what the program asked last, or all: the bus does not write it again either."""
        for service in self._services:
            service._lose(whole)
        self._asked = None
        self._unbound(True)

    def is_connected(self) -> bool:
        return self._bind()

    def device_id(self) -> str | None:
        return self._device.id.hex() if self._bind() else None

    def identify(self) -> None:
        if self._bind():
            get_bus().command(self._device, CONTROL, 0x81)


def has_nan(*values: float | tuple | list) -> bool:
    for value in values:
        if isinstance(value, (tuple, list)):
            if has_nan(*value):
                return True
        elif value - value != 0:  # nan or infinite: nan - nan and inf - inf are nan
            return True
    return False


# Loaded on first use, each from its own file: RgbRing from jacdac_rgbring.
def __getattr__(name: str) -> "LazyName":
    file = "jacdac_" + name.lower()
    try:
        value = getattr(__import__(file), name)
    except ImportError as error:
        if file in str(error):  # else a file that the module needs is missing: say which
            raise AttributeError(name)  # noqa: B904 (no chaining in MicroPython)
        raise
    globals()[name] = value
    return value
