"""Command core of the Jacdac module emulator.

Runs on CPython and MicroPython. Command lines come in, `OK <json>` or
`ERR <message>` go out; received packets come in, packets to send go out. The
core never reads a clock: every call gets `now_ms`, and times are compared as
differences, so a board loop can feed it tick differences.
"""

import binascii
import json
import struct

from jacdac_model import (
    BUTTON,
    ENCODER,
    GESTURES,
    INITIALIZING,
    INTENSITY,
    KINDS,
    POWER_STATUS,
    READING,
    READY,
    SLEEPERS,
    SLEEPING,
    STATUS,
    STREAMING_SAMPLES,
    acidity,
    climate,
    forces,
    make_module,
    range_cm,
    ratio,
)

# 2: the kit B modules and their commands, 3: three sensors of the Climate Action Kit, 4: its
# Dial, Touch Sensor, LED Lights and Line Sensor, 5: the pH Sensor, 6: `restart <id> <ms>`, and
# a restart allowed as soon as the module has announced once.
PROTOCOL = 6
MAX_LOG = 32
ANNOUNCE_MS = 523  # the kit modules: 522 to 524
STREAM_MS = 102  # between two readings sent by a module, whatever streaming_interval says
COPY_MS = (0, 20, 120)  # when the copies of an event leave, read on the kit
HOLD = 0x81
CLICK_DOWN_MS = 50
CLICK_PERIOD_MS = 100
HOLD_MS = 500
BUTTON_PRESSURE = 0x101
NOT_VISIBLE = "restart not visible yet"
NOTHING = ()  # what an idle call returns: shared, nothing allocated
MAX_LINE = 256  # a longer command line is dropped without an answer
CHUNK = 32  # characters written in one turn: about 3 ms at 115200 baud
MAX_WAITING = 8  # lines waiting to be written, past which a LOG line is dropped


class LineReader:
    """Assembles text pieces into complete lines (without the line end).

    Ctrl-C (0x03) is dropped: the client writes it to stop a program and it may reach a
    running emulator. A line longer than MAX_LINE characters is dropped whole, without an
    answer; the lines after it are read normally.
    """

    def __init__(self):
        self.rest = ""
        self.skipping = False  # the end of an overlong line is still to come

    def feed(self, data):
        if not data:
            return NOTHING
        if "\x03" in data:
            data = data.replace("\x03", "")
        parts = (self.rest + data).split("\n")
        self.rest = parts.pop()
        if self.skipping and parts:
            parts.pop(0)
            self.skipping = False
        if len(self.rest) > MAX_LINE:
            self.rest = ""
            self.skipping = True
        return [part.rstrip("\r") for part in parts if len(part) <= MAX_LINE]


class Output:
    """The lines to print, handed out in small pieces: writing them must not stop the loop."""

    def __init__(self):
        self.lines = []  # whole lines, the first one possibly partly written
        self.written = 0  # characters of the first line already handed out

    def put(self, line):
        """Queue a line. A LOG line is dropped when many wait: answers are never dropped."""
        if len(self.lines) < MAX_WAITING or not line.startswith("LOG "):
            self.lines.append(line)

    def piece(self):
        """The next characters to write, at most CHUNK plus a line end.

        Returns "", without allocating, when nothing waits. A line is finished before the
        next one starts.
        """
        if not self.lines:
            return ""
        line = self.lines[0]
        piece = line[self.written : self.written + CHUNK]
        self.written += CHUNK
        if self.written >= len(line):
            del self.lines[0]
            self.written = 0
            piece += "\n"
        return piece


class Slot:
    """A plugged module and what the emulator tracks around its model."""

    def __init__(self, model, kind, now_ms):
        self.model = model
        self.kind = kind
        self.announcing = True
        self.next_announce = now_ms
        self.announced = 0  # restart counter of the last announce sent
        self.gets = 0
        self.dropped = 0
        self.pressed_at = None  # when the button went down, None when it is up
        self.next_hold = None
        self.streams = {}  # service index -> when its next reading is due
        self.waking = {}  # service index -> when a sensor that wakes is ready


def _percent(text, low):
    value = float(text)
    if value < low or value > 100:
        raise ValueError("percent out of range")
    return value


def _number(text, low, high):
    value = float(text)
    if not low <= value <= high:  # also refuses nan
        raise ValueError("%s is not between %s and %s" % (text, low, high))
    return value


def _hexid(text):
    if len(text) != 16:
        raise ValueError("an id is 16 hex digits")
    return binascii.unhexlify(text)


class Emulator:
    def __init__(self, impl="micropython"):
        self.impl = impl
        self.slots = {}  # device id bytes -> Slot
        self.order = {}  # kind -> modules plugged since the last reset
        self.answers = []  # (device_id, index, command, payload)
        self.events = []  # [due_ms, device_id, index, command, payload, last copy]
        self.delayed = []  # [due_ms, command line]
        self.next_announce = None  # earliest announce due, None when nothing announces
        self.next_hold = None  # earliest hold event due, None when no button is down
        self.next_stream = None  # earliest reading due, None when no service streams
        self.resets = 0  # counts `reset`, so that a delayed one is noticed by due()
        self.reset_stats()

    def reset_stats(self):
        self.frames = 0
        self.gets = 0
        self.sets = 0
        self.commands = 0
        self.bad_crcs = 0

    # Line interface

    def execute(self, line, now_ms):
        try:
            words = line.strip().split()
            if not words:
                return "ERR empty command"
            handler = getattr(self, "cmd_" + words[0], None)
            if handler is None:
                return "ERR unknown command " + words[0]
            return "OK " + json.dumps(handler(words[1:], now_ms))
        except Exception as error:
            return "ERR %s" % (error,)

    # Packets

    def bad_crc(self, n=1):
        self.bad_crcs += n

    def receive(self, flags, device_id, packets, crc, now_ms):
        if flags & 0x01:  # not the emulator's own echo, nor another module's frame
            self.frames += 1
        device_id = bytes(device_id)
        for index, command, payload in packets:
            if flags & 0x01:
                kind = command & 0xF000
                if kind == 0x1000:
                    self.gets += 1
                elif kind == 0x2000:
                    self.sets += 1
                else:
                    self.commands += 1
            for ident, slot in self.slots.items():
                model = slot.model
                addressed = flags & 0x01 and ident == device_id and not model.silent
                if addressed:
                    self._settle(slot, now_ms)
                    if command & 0xF000 == 0x1000:
                        slot.gets += 1
                for answer in model.handle(flags, device_id, index, command, payload, crc):
                    self.answers.append((ident, answer[0], answer[1], answer[2]))
                if addressed and command == 0x2000 | STREAMING_SAMPLES:
                    self._stream(slot, index, now_ms)
                if addressed and index in model.true_readings:
                    self._sleep_or_wake(slot, index, command, payload, now_ms)
        for slot in self.slots.values():
            self._trim(slot)

    def _trim(self, slot):
        for log in (slot.model.writes, slot.model.commands):
            excess = len(log) - MAX_LOG
            if excess > 0:
                del log[:excess]
                slot.dropped += excess

    def due(self, now_ms):
        """The packets (device_id, index, command, payload) to send now.

        Returns NOTHING, without allocating, when nothing is queued nor due.
        """
        upcoming = self.next_announce
        if not (
            self.answers
            or self.events
            or self.delayed
            or (upcoming is not None and now_ms - upcoming >= 0)
            or (self.next_hold is not None and now_ms - self.next_hold >= 0)
            or (self.next_stream is not None and now_ms - self.next_stream >= 0)
        ):
            return NOTHING
        if self.delayed:
            self._run_delayed(now_ms)
        if self.next_hold is not None and now_ms - self.next_hold >= 0:
            self._send_holds(now_ms)
        out = self.answers
        self.answers = []
        upcoming = None
        slots = self.slots
        for ident in slots:
            slot = slots[ident]
            if not slot.announcing:
                continue
            if now_ms - slot.next_announce >= 0:
                model = slot.model
                slot.announced = model.restarts
                out.append((ident, 0, 0x0000, model.announce_payload()))
                model.climb()
                slot.next_announce += ANNOUNCE_MS
                if now_ms - slot.next_announce >= 0:
                    slot.next_announce = now_ms + ANNOUNCE_MS
            if upcoming is None or slot.next_announce - upcoming < 0:
                upcoming = slot.next_announce
        self.next_announce = upcoming
        if self.events:
            events = []
            for item in self.events:
                if now_ms - item[0] >= 0:
                    slot = slots.get(item[1])
                    if slot is not None and not slot.model.silent:
                        out.append((item[1], item[2], item[3], item[4]))
                else:
                    events.append(item)
            self.events = events
        if self.next_stream is not None and now_ms - self.next_stream >= 0:
            self._send_readings(out, now_ms)
        return out or NOTHING

    def _run_delayed(self, now_ms):
        # Take the list first: a delayed command may add actions (click) or clear them
        # (reset); the actions not yet due are put back unless a reset ran.
        pending, self.delayed = self.delayed, []
        resets = self.resets
        later = []
        for item in pending:
            if self.resets != resets:
                return  # a reset ran: the older actions are gone
            if now_ms - item[0] >= 0:
                self.execute(item[1], now_ms)
            else:
                later.append(item)
        if self.resets == resets and later:
            self.delayed = later + self.delayed

    def _send_holds(self, now_ms):
        for slot in self.slots.values():
            if slot.next_hold is not None and now_ms - slot.next_hold >= 0:
                held = slot.next_hold - slot.pressed_at
                self._send_event(slot, self._button_index(slot), HOLD, now_ms, held)
                slot.next_hold += HOLD_MS
        self._plan_holds()

    def _plan_holds(self):
        """Keep the earliest hold due, so that an idle due() has one time to compare."""
        self.next_hold = None
        for slot in self.slots.values():
            when = slot.next_hold
            if when is not None and (self.next_hold is None or when - self.next_hold < 0):
                self.next_hold = when

    def _stream(self, slot, index, now_ms):
        """The board wrote streaming_samples: readings start one period later, 0 stops them."""
        left = slot.model.registers.get((index, STREAMING_SAMPLES))
        if left is None:
            return  # not a sensor service
        if left and left[0]:
            slot.streams[index] = now_ms + STREAM_MS
        else:
            slot.streams.pop(index, None)
        self._plan_streams()

    def _sleep_or_wake(self, slot, index, command, payload, now_ms):
        """What a packet does to a sensor that sleeps: called once it has been answered."""
        registers = slot.model.registers
        if command == 0x2000 | INTENSITY and not any(payload):
            slot.waking.pop(index, None)
            slot.model.sleep(index)
            registers[(index, STREAMING_SAMPLES)] = b"\x00"
            self._stream(slot, index, now_ms)
        elif registers[(index, STATUS)] == SLEEPING and (
            command in (0x2000 | INTENSITY, 0x1000 | READING)
            or (command == 0x2000 | STREAMING_SAMPLES and any(payload))
        ):
            registers[(index, STATUS)] = INITIALIZING
            slot.waking[index] = now_ms + SLEEPERS[slot.kind][1][index]
        elif command == 0x1000 | READING and index not in slot.waking:
            registers[(index, STATUS)] = READY

    def _settle(self, slot, now_ms):
        """End the waking of the services whose time has come."""
        if slot.waking:
            for index in list(slot.waking):
                if now_ms - slot.waking[index] >= 0:
                    del slot.waking[index]
                    slot.model.wake(index)

    def _set_readings(self, slot, readings, now_ms):
        self._settle(slot, now_ms)
        model = slot.model
        model.true_readings = readings
        for index in readings:
            if model.registers[(index, STATUS)] != SLEEPING and index not in slot.waking:
                model.registers[(index, READING)] = readings[index]

    def _send_readings(self, out, now_ms):
        for ident, slot in self.slots.items():
            model = slot.model
            self._settle(slot, now_ms)
            for index in list(slot.streams):
                if now_ms - slot.streams[index] < 0:
                    continue
                reading = model.registers.get((index, READING))
                if reading is not None and not model.silent:
                    out.append((ident, index, 0x1000 | READING, reading))
                    if index in model.true_readings and index not in slot.waking:
                        model.registers[(index, STATUS)] = READY
                left = model.registers[(index, STREAMING_SAMPLES)][0] - 1
                model.registers[(index, STREAMING_SAMPLES)] = bytes((left,))
                if left:
                    slot.streams[index] += STREAM_MS
                else:
                    del slot.streams[index]
        self._plan_streams()

    def _plan_streams(self):
        self.next_stream = None
        for slot in self.slots.values():
            for when in slot.streams.values():
                if self.next_stream is None or when - self.next_stream < 0:
                    self.next_stream = when

    def _wake(self, when):
        """An announce is due at `when`: due() must not skip it."""
        if self.next_announce is None or when - self.next_announce < 0:
            self.next_announce = when

    # Helpers

    def _slot(self, text):
        slot = self.slots.get(_hexid(text.lower()))
        if slot is None:
            raise ValueError("unknown module " + text)
        return slot

    def _slot_of_kind(self, text, *kinds):
        slot = self._slot(text)
        if slot.kind not in kinds:
            raise ValueError("this command needs a module of kind " + " or ".join(kinds))
        return slot

    def _argument_count(self, args, low, high):
        if len(args) < low or len(args) > high:
            raise ValueError("wrong number of arguments")

    def _send_event(self, slot, index, code, now_ms, ms=None, payload=b""):
        ident = slot.model.id
        # A new event replaces the last copy of the module's previous one, as on the kit.
        self.events = [e for e in self.events if e[1] != ident or not e[5] or now_ms - e[0] >= 0]
        index, command, payload = slot.model.event(index, code, payload)
        for delay in COPY_MS:
            if ms is not None:  # each copy of a hold gives the time at which it leaves
                payload = struct.pack("<I", ms + delay if code == HOLD else ms)
            last = delay == COPY_MS[-1]
            self.events.append([now_ms + delay, ident, index, command, payload, last])

    def _button_index(self, slot):
        if BUTTON not in slot.model.services:
            raise ValueError("%s has no button" % slot.kind)
        return slot.model.services.index(BUTTON) + 1

    def _press(self, slot, down, now_ms):
        index = self._button_index(slot)
        pressure = 65535 if down else 0
        slot.model.registers[(index, BUTTON_PRESSURE)] = struct.pack("<H", pressure)
        if down:
            slot.pressed_at = now_ms
            slot.next_hold = now_ms + HOLD_MS
            self._send_event(slot, index, 0x01, now_ms)
        else:
            held = 0 if slot.pressed_at is None else now_ms - slot.pressed_at
            slot.pressed_at = slot.next_hold = None
            self._send_event(slot, index, 0x02, now_ms, held)
        self._plan_holds()

    # Commands: each takes the words after the command name, returns a dict

    def cmd_hello(self, args, now_ms):
        return {"protocol": PROTOCOL, "impl": self.impl}

    def cmd_reset(self, args, now_ms):
        self.slots = {}
        self.order = {}
        self.answers = []
        self.events = []
        self.delayed = []
        self.next_announce = None
        self.next_hold = None
        self.next_stream = None
        self.resets += 1
        return {}

    def cmd_plug(self, args, now_ms):
        self._argument_count(args, 1, 2)
        kind = args[0]
        if kind not in KINDS:
            raise ValueError("unknown kind " + kind)
        order = self.order.get(kind, 0) + 1
        if len(args) == 2:
            ident = _hexid(args[1].lower())
        else:
            ident = binascii.unhexlify("ee%02x0000000000%02x" % (KINDS[kind][0], order))
        if ident in self.slots:
            raise ValueError("id already plugged")
        self.order[kind] = order
        self.slots[ident] = Slot(make_module(kind, ident), kind, now_ms)
        self._wake(now_ms)
        return {"id": binascii.hexlify(ident).decode()}

    def cmd_unplug(self, args, now_ms):
        self._argument_count(args, 1, 1)
        slot = self._slot(args[0])
        slot.announcing = False
        slot.model.silent = True
        return {}

    def cmd_replug(self, args, now_ms):
        self._argument_count(args, 1, 2)
        slot = self._slot(args[0])
        if args[1:] not in ([], ["cold"]):
            raise ValueError("replug takes cold or nothing")
        slot.announcing = True
        slot.next_announce = now_ms
        slot.model.silent = False
        if len(args) == 2:  # the cable also cut its supply
            self._power_up(slot, now_ms)
        self._wake(now_ms)
        return {}

    def cmd_restart(self, args, now_ms):
        self._argument_count(args, 1, 2)
        slot = self._slot(args[0])
        late = int(args[1]) if len(args) == 2 else 0
        if late < 0:
            raise ValueError("delay must not be negative")
        # Not announced since its last start: the board would see one restart for two.
        if not slot.announced:
            raise ValueError(NOT_VISIBLE)
        if not slot.announcing:
            raise ValueError("module is unplugged")
        self._power_up(slot, now_ms, late)
        return {}

    def _power_up(self, slot, now_ms, late=0):
        """The module starts again, with its registers and counters as new.

        Its first announce leaves `late` ms later: meanwhile it answers and tells its events.
        """
        model = slot.model
        model.restarts = 1
        model.counter = 0
        model.registers = make_module(slot.kind, model.id).registers
        model.pixels = b""
        slot.waking = {}
        slot.pressed_at = slot.next_hold = None
        self._plan_holds()
        # After the restart announce, the library would take an older copy for a new event.
        self.events = [e for e in self.events if e[1] != model.id]
        slot.streams = {}
        self._plan_streams()
        slot.announced = 0
        slot.next_announce = now_ms + late
        self._wake(slot.next_announce)

    def cmd_press(self, args, now_ms):
        self._argument_count(args, 1, 1)
        self._press(self._slot(args[0]), True, now_ms)
        return {}

    def cmd_release(self, args, now_ms):
        self._argument_count(args, 1, 1)
        self._press(self._slot(args[0]), False, now_ms)
        return {}

    def cmd_click(self, args, now_ms):
        self._argument_count(args, 1, 2)
        slot = self._slot(args[0])
        self._button_index(slot)
        count = int(args[1]) if len(args) == 2 else 1
        if count < 1:
            raise ValueError("count must be at least 1")
        ident = args[0]
        for n in range(count):
            start = now_ms + n * CLICK_PERIOD_MS
            self._later(start, "press " + ident, now_ms)
            self._later(start + CLICK_DOWN_MS, "release " + ident, now_ms)
        return {}

    def _later(self, when, line, now_ms):
        if when == now_ms:
            self.execute(line, now_ms)
        else:
            self.delayed.append([when, line])

    def cmd_turn(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot(args[0])
        if ENCODER not in slot.model.services:
            raise ValueError("turn needs a rotary or a dial")
        clicks = int(args[1])
        key = (slot.model.services.index(ENCODER) + 1, READING)
        position = struct.unpack("<i", slot.model.registers[key])[0] + clicks
        position = (position + 0x80000000) % 0x100000000 - 0x80000000
        slot.model.registers[key] = struct.pack("<i", position)
        return {"position": position}

    def cmd_level(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot(args[0])
        key = (1, 0x101)
        if slot.kind in ("light", "solar"):
            slot.model.registers[key] = struct.pack(
                "<H", round(_percent(args[1], 0) * 65535 / 100)
            )
        elif slot.kind == "slider":
            high = round(_percent(args[1], 0) * 255 / 100)
            slot.model.registers[key] = struct.pack("<H", high << 8)
        elif slot.kind == "magnet":
            slot.model.registers[key] = struct.pack(
                "<h", round(_percent(args[1], -100) * 32767 / 100)
            )
        elif slot.kind == "moisture":
            self._set_readings(slot, ratio(_number(args[1], 0, 100)), now_ms)
        else:
            raise ValueError("%s has no level" % slot.kind)
        return {}

    def cmd_magnet(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot(args[0])
        if slot.kind != "magnet":
            raise ValueError("magnet needs a magnet module")
        if args[1] == "in":
            slot.model.registers[(1, 0x101)] = struct.pack("<h", round(50 * 32767 / 100))
            self._send_event(slot, 1, 0x01, now_ms)
        elif args[1] == "out":
            slot.model.registers[(1, 0x101)] = struct.pack("<h", 0)
            self._send_event(slot, 1, 0x02, now_ms)
        else:
            raise ValueError("magnet takes in or out")
        return {}

    def cmd_climate(self, args, now_ms):
        self._argument_count(args, 3, 3)
        slot = self._slot_of_kind(args[0], "env")
        readings = climate(_number(args[1], -40, 125), _number(args[2], 0, 100))
        self._set_readings(slot, readings, now_ms)
        return {}

    def cmd_distance(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot_of_kind(args[0], "sonar", "ultrasonic")
        self._set_readings(slot, range_cm(_number(args[1], 0, 1000)), now_ms)
        return {}

    def cmd_ph(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot_of_kind(args[0], "ph")
        self._set_readings(slot, acidity(_number(args[1], 0, 14)), now_ms)
        return {}

    def cmd_line(self, args, now_ms):
        self._argument_count(args, 4, 4)
        slot = self._slot_of_kind(args[0], "line")
        # The module only tells dark or bright: 0 or 100 %.
        spots = [100 if _number(p, 0, 100) >= 50 else 0 for p in args[1:]]
        self._set_readings(slot, ratio(*spots), now_ms)
        return {}

    def cmd_force(self, args, now_ms):
        self._argument_count(args, 4, 4)
        slot = self._slot_of_kind(args[0], "accelerometer")
        self._set_readings(slot, forces(*[_number(g, -16, 16) for g in args[1:]]), now_ms)
        return {}

    def cmd_gesture(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot_of_kind(args[0], "accelerometer")
        if args[1] not in GESTURES:
            raise ValueError("unknown gesture " + args[1])
        self._settle(slot, now_ms)
        told = slot.model.registers[(1, STATUS)] == READY  # asleep, the module tells nothing
        if told:
            self._send_event(slot, 1, GESTURES[args[1]], now_ms)
        return {"told": told}

    def cmd_power(self, args, now_ms):
        self._argument_count(args, 2, 2)
        slot = self._slot_of_kind(args[0], "power")
        if args[1] not in POWER_STATUS:
            raise ValueError("power takes " + ", ".join(POWER_STATUS))
        status = bytes((POWER_STATUS.index(args[1]),))
        if slot.model.registers[(1, 0x181)] != status:
            slot.model.registers[(1, 0x181)] = status
            self._send_event(slot, 1, 0x03, now_ms, payload=status)  # power_status_changed
        return {}

    def cmd_mute(self, args, now_ms):
        self._argument_count(args, 2, 2)
        model = self._slot(args[0]).model
        what = args[1]
        if what not in ("get", "ack", "none"):
            raise ValueError("mute takes get, ack or none")
        model.answers_gets = what != "get"
        model.acks = what != "ack"
        return {}

    def cmd_state(self, args, now_ms):
        self._argument_count(args, 1, 1)
        slot = self._slot(args[0])
        model = slot.model
        self._settle(slot, now_ms)
        registers = {}
        for (index, reg), value in model.registers.items():
            registers["%d:%03x" % (index, reg)] = binascii.hexlify(value).decode()
        self._trim(slot)
        state = {
            "kind": slot.kind,
            "plugged": slot.announcing and not model.silent,
            "restarts": slot.announced,  # the last counter announced: what the board saw
            "registers": registers,
            "writes": [[i, r, binascii.hexlify(v).decode()] for i, r, v in model.writes],
            "commands": [[i, c, binascii.hexlify(v).decode()] for i, c, v in model.commands],
            "dropped": slot.dropped,
            "gets": slot.gets,
        }
        if slot.kind == "strip":
            state["pixels"] = binascii.hexlify(model.pixels).decode()
            state["shows"] = model.shows
        del model.writes[:]
        del model.commands[:]
        slot.dropped = 0
        return state

    def cmd_stats(self, args, now_ms):
        stats = {
            "frames": self.frames,
            "gets": self.gets,
            "sets": self.sets,
            "commands": self.commands,
            "bad_crc": self.bad_crcs,
        }
        self.reset_stats()
        return stats

    def cmd_after(self, args, now_ms):
        if len(args) < 2:
            raise ValueError("after takes a delay and a command")
        delay = int(args[0])
        if delay < 0:
            raise ValueError("delay must not be negative")
        self.delayed.append([now_ms + delay, " ".join(args[1:])])
        return {}
