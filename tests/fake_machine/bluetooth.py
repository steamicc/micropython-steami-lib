"""Fake bluetooth module: a BLE radio that refuses to advertise and scan at once.

FakeBLE records the gap_advertise() and gap_scan() calls and keeps the state
of the radio. Like the BLE HCI Layer stack of the STeaMi (STM32WB55, tried on
a V1c on 2026-12-08), it refuses gap_scan() while advertising
(OSError -642) and gap_advertise() while scanning (OSError -524), until the
scan is done.

The test drives the air: hear() delivers a _IRQ_SCAN_RESULT while a scan
runs, finish_scan() ends a timed scan with _IRQ_SCAN_DONE. gap_scan(None)
also sends _IRQ_SCAN_DONE, as MicroPython does when it stops a running scan.
Events are queued and delivered by pump(), as the scheduler does; with
sync=True they are delivered inside the call that raises them, as with
MICROPY_PY_BLUETOOTH_USE_SYNC_EVENTS. Addresses and frames reach the handler
as memoryviews that the fake overwrites afterwards: a handler that keeps
them without copying sees the bytes change.
"""

IRQ_SCAN_RESULT = 5
IRQ_SCAN_DONE = 6

# Advertising types of _IRQ_SCAN_RESULT.
ADV_IND = 0
ADV_NONCONN_IND = 3
SCAN_RSP = 4

E_ADVERTISING = -642  # gap_scan() refused while advertising
E_SCANNING = -524  # gap_advertise() refused while scanning

MAC = bytes((0x02, 0x03, 0x62, 0x22, 0x37, 0xDE))

# Characteristic flags, with the values of MicroPython's bluetooth module.
FLAG_READ = 0x0002
FLAG_WRITE = 0x0008
FLAG_NOTIFY = 0x0010


class UUID(object):
    """bluetooth.UUID: a 16-bit UUID, compared by value."""

    def __init__(self, value):
        self.value = value

    def __eq__(self, other):
        return isinstance(other, UUID) and other.value == self.value

    def __hash__(self):
        return hash(self.value)

    def __repr__(self):
        return "UUID(0x{:04X})".format(self.value)


class FakeBLE(object):
    """bluetooth.BLE: the calls Radio makes, and what the test sends over the air."""

    def __init__(self):
        self.fail_active = None  # an exception active(True) raises
        self.inactive = False  # active(True) returns False
        self.sync = False
        self._active = False
        self.handler = None
        self.advertising = None  # (interval_us, adv_data, connectable) while advertising
        self.scanning = None  # (duration_ms, interval_us, window_us, active) while scanning
        self.calls = []
        self.queue = []
        self.mac = MAC
        self.refused = []  # the OSError codes raised, to check that Radio never trips the stack
        self.fail_next = None  # an OSError the next gap_advertise() or gap_scan() start raises
        self.clock = lambda: 0  # when a scan starts, for a timed scan the test runs
        self.scan_started = None
        self.services = None  # what gatts_register_services() received
        self.values = {}  # the value of each characteristic, by handle

    # --- bluetooth.BLE ---

    def active(self, value=None):
        if value is not None:
            if value and self.fail_active is not None:
                raise self.fail_active
            self._active = bool(value) and not self.inactive
            if not self._active:
                self.advertising = self.scanning = None
        return self._active

    def config(self, name):
        assert name == "mac"
        assert self._active, "config('mac') before active(True)"
        return (0, self.mac)

    def irq(self, handler):
        self.handler = handler

    def gatts_register_services(self, services):
        """One handle per characteristic, in order, as the stack returns them."""
        assert self._active
        self.services = services
        handles = []
        for _uuid, characteristics in services:
            service = []
            for _characteristic in characteristics:
                handle = 16 + len(self.values)
                self.values[handle] = b""
                service.append(handle)
            handles.append(tuple(service))
        return tuple(handles)

    def gatts_write(self, handle, data, send_update=False):
        assert handle in self.values, "gatts_write() on an unknown handle"
        self.values[handle] = bytes(data)

    def gatts_read(self, handle):
        return self.values[handle]

    def gap_advertise(self, interval_us, adv_data=None, *, resp_data=None, connectable=True):
        assert self._active
        self.calls.append(
            ("advertise", interval_us, None if adv_data is None else bytes(adv_data))
        )
        if interval_us is None:
            self.advertising = None
            return
        if self.scanning is not None:
            self.refused.append(E_SCANNING)
            raise OSError(E_SCANNING)
        self._injected()
        self.advertising = (interval_us, bytes(adv_data), connectable)

    def gap_scan(self, duration_ms, interval_us=1280000, window_us=11250, active=False):
        assert self._active
        self.calls.append(("scan", duration_ms))
        if duration_ms is None:
            if self.scanning is not None:
                self.scanning = None
                self._event(IRQ_SCAN_DONE, None)
            return
        if self.advertising is not None:
            self.refused.append(E_ADVERTISING)
            raise OSError(E_ADVERTISING)
        assert self.scanning is None, "gap_scan() while a scan runs"
        self._injected()
        self.scanning = (duration_ms, interval_us, window_us, active)
        self.scan_started = self.clock()

    def _injected(self):
        error, self.fail_next = self.fail_next, None
        if error is not None:
            raise error

    # --- the air, driven by the test ---

    def hear(self, addr, rssi, adv, adv_type=ADV_NONCONN_IND, addr_type=0):
        """A frame on the air: delivered only while a scan runs. True when delivered."""
        if self.scanning is None:
            return False
        a = bytearray(addr)
        d = bytearray(adv)
        self._event(IRQ_SCAN_RESULT, (addr_type, memoryview(a), adv_type, rssi, memoryview(d)))
        self.pump()
        # The stack reuses its buffers for the next event.
        for buf in (a, d):
            for i in range(len(buf)):
                buf[i] = 0xEE
        return True

    def finish_scan(self):
        """The duration of the running scan elapsed: _IRQ_SCAN_DONE."""
        assert self.scanning is not None, "no scan to finish"
        assert self.scanning[0] != 0, "a scan of duration 0 never ends by itself"
        self.scanning = None
        self._event(IRQ_SCAN_DONE, None)

    def pump(self):
        """Deliver the queued events, as the scheduler does."""
        while self.queue:
            event, data = self.queue.pop(0)
            if self.handler is not None:
                self.handler(event, data)

    def _event(self, event, data):
        self.queue.append((event, data))
        if self.sync:
            self.pump()


def frame(name, data=None, flags=False):
    """An advertising frame: Flags (optional), complete name, manufacturer data."""
    out = bytearray()
    if flags:
        out += bytes((2, 0x01, 0x06))
    if name is not None:
        n = name.encode()
        out += bytes((len(n) + 1, 0x09)) + n
    if data is not None:
        out += bytes((len(data) + 1, 0xFF)) + bytes(data)
    return bytes(out)


def module(ble):
    """A bluetooth module whose BLE() returns ble, the one radio, as on the board."""
    import types

    m = types.ModuleType("bluetooth")
    m.BLE = lambda: ble
    m.UUID = UUID
    m.FLAG_READ = FLAG_READ
    m.FLAG_WRITE = FLAG_WRITE
    m.FLAG_NOTIFY = FLAG_NOTIFY
    return m
