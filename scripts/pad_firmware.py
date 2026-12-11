"""Pad the MicroPython firmware with 0xFF up to a 4 KB flash sector (#746).

When a firmware that ends in the middle of a 4 KB sector of the STM32WB55 is
copied to the STeaMi DAPLink drive, its last sector is not written: the board
locks up at boot. Padding the file with erased flash (0xFF) up to the next
sector boundary makes DAPLink write it in full. The padding is erased flash,
so the board runs exactly the same program.

Usage:
    python scripts/pad_firmware.py firmware.bin firmware.hex

Each file is padded in place, by its extension (.bin or .hex). Padding a file
twice changes nothing.
"""

import sys
from pathlib import Path

SECTOR = 4096  # STM32WB55 flash page
RECORD = 16  # data bytes per Intel HEX record, as the MicroPython build writes


def pad_bin(data, sector=SECTOR):
    """Return data followed by 0xFF up to a multiple of sector bytes."""
    return data + b"\xff" * (-len(data) % sector)


def _record(kind, address, data):
    body = bytes([len(data), (address >> 8) & 0xFF, address & 0xFF, kind]) + bytes(data)
    return ":" + (body + bytes([-sum(body) & 0xFF])).hex().upper()


def pad_hex(text, sector=SECTOR):
    """Return the Intel HEX text with 0xFF data up to the next sector boundary.

    The padding records go after the last data record, before the start
    address and end-of-file records, with an extended linear address record
    whenever the padding enters a new 64 KB segment.
    """
    lines = text.split()
    upper, end, last_data = 0, 0, -1
    for i, line in enumerate(lines):
        raw = bytes.fromhex(line[1:])
        count, address, kind = raw[0], int.from_bytes(raw[1:3], "big"), raw[3]
        if kind == 4:
            upper = int.from_bytes(raw[4:6], "big") << 16
        elif kind == 0:
            end = max(end, upper + address + count)
            last_data = i
    stop = end + (-end % sector)
    if last_data < 0 or stop == end:
        return text
    segment = None
    for i in range(last_data, -1, -1):  # the segment in force after the last data record
        raw = bytes.fromhex(lines[i][1:])
        if raw[3] == 4:
            segment = int.from_bytes(raw[4:6], "big")
            break
    padding = []
    address = end
    while address < stop:
        if address >> 16 != segment:
            segment = address >> 16
            padding.append(_record(4, 0, segment.to_bytes(2, "big")))
        size = min(RECORD - address % RECORD, stop - address, 0x10000 - (address & 0xFFFF))
        padding.append(_record(0, address & 0xFFFF, b"\xff" * size))
        address += size
    lines[last_data + 1 : last_data + 1] = padding
    return "\n".join(lines) + "\n"


def main(argv=None):
    for name in sys.argv[1:] if argv is None else argv:
        path = Path(name)
        if path.suffix == ".bin":
            path.write_bytes(pad_bin(path.read_bytes()))
        elif path.suffix == ".hex":
            path.write_text(pad_hex(path.read_text()))
        else:
            raise SystemExit(f"pad_firmware.py: {name}: expected a .bin or a .hex file")
        print(f"Padded to a {SECTOR}-byte sector: {name}")


if __name__ == "__main__":
    main()
