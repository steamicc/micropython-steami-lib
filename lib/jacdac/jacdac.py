# Jacdac client for the STeaMi board: the kit modules on the Jacdac connector.
# Frames, bus, and the Service and Module bases; each module class lives in
# its own file (jacdac_<module>.py), loaded on first use.
from micropython import const

CMD_FLAG = const(0x01)
ACK_FLAG = const(0x02)
CLASS_FLAG = const(0x04)
CONTROL = const(0)
BROADCAST = const(0x3D)
ACK_INDEX = const(0x3F)
GET = const(0x1000)
SET = const(0x2000)
NAN = float("nan")


def _say(who, detail, code):
    print("[STeaMi] {}: {} ({})".format(who, detail, code))  # noqa: T201 (coded messages)


try:
    from jacdac_native import crc16, frame_end

    NATIVE = True
except (ImportError, ValueError) as error:
    NATIVE = False
    if isinstance(error, ValueError):
        # A .mpy file built for another firmware: the plain-Python versions run.
        _say("Jacdac", "native code not loadable, update the firmware for speed", "J03")

    def crc16(buf, start, end):
        c = 0xFFFF
        for i in range(start, end):
            c ^= buf[i] << 8
            for _ in range(8):
                c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
        return c

    def frame_end(buf, start, n):
        if start + 12 > n:
            return -1
        size = buf[start + 2]
        end = start + 12 + size
        if size < 4 or end > n:
            return -1
        if buf[start] | buf[start + 1] << 8 != crc16(buf, start + 2, end):
            return -1
        return end


def pack_frame(device_id, flags, service_index, command, payload=b""):
    n = len(payload)
    packet = bytearray(4 + n + (-n) % 4)
    packet[0] = n
    packet[1] = service_index
    packet[2] = command & 0xFF
    packet[3] = command >> 8
    packet[4 : 4 + n] = payload
    frame = bytearray(12 + len(packet))
    frame[2] = len(packet)
    frame[3] = flags
    frame[4:12] = device_id
    frame[12:] = packet
    c = crc16(frame, 2, len(frame))
    frame[0] = c & 0xFF
    frame[1] = c >> 8
    return bytes(frame)


def iter_packets(buf, start, end):
    flags = buf[start + 3]
    device_id = bytes(buf[start + 4 : start + 12])
    p = start + 12
    while p + 4 <= end:
        n = buf[p]
        yield (
            flags,
            device_id,
            buf[p + 1],
            buf[p + 2] | buf[p + 3] << 8,
            bytes(buf[p + 4 : p + 4 + n]),
        )
        p += (4 + n + 3) & ~3
