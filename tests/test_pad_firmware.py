"""Tests for scripts/pad_firmware.py (#746).

DAPLink does not write the last flash sector of a firmware that ends in the
middle of a 4 KB sector when it is copied to the STeaMi drive: the board then
locks up at boot. The build pads firmware.bin and firmware.hex with 0xFF up to
a sector boundary.
"""

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).parent.parent

_spec = importlib.util.spec_from_file_location(
    "pad_firmware", REPO / "scripts" / "pad_firmware.py"
)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
pad_bin = _module.pad_bin
pad_hex = _module.pad_hex
main = _module.main

SECTOR = 4096


def _record(kind, address, data):
    """One Intel HEX record, with its checksum."""
    body = bytes([len(data), (address >> 8) & 0xFF, address & 0xFF, kind]) + bytes(data)
    return ":" + (body + bytes([-sum(body) & 0xFF])).hex().upper()


def _hex_file(base, data):
    """An Intel HEX file of data at base, as the MicroPython build writes it."""
    lines = [_record(4, 0, (base >> 16).to_bytes(2, "big"))]
    upper = base >> 16
    for offset in range(0, len(data), 16):
        address = base + offset
        if address >> 16 != upper:
            upper = address >> 16
            lines.append(_record(4, 0, upper.to_bytes(2, "big")))
        lines.append(_record(0, address & 0xFFFF, data[offset : offset + 16]))
    lines.append(_record(5, 0, (base + 0xD65).to_bytes(4, "big")))
    lines.append(":00000001FF")
    return "\n".join(lines) + "\n"


def _parse(text):
    """{address: byte} of the data records; checks every checksum."""
    memory, upper = {}, 0
    for line in text.split():
        raw = bytes.fromhex(line[1:])
        assert sum(raw) & 0xFF == 0, line
        count, address, kind = raw[0], int.from_bytes(raw[1:3], "big"), raw[3]
        if kind == 4:
            upper = int.from_bytes(raw[4:6], "big") << 16
        elif kind == 0:
            for i, byte in enumerate(raw[4 : 4 + count]):
                memory[upper + address + i] = byte
    return memory


def test_bin_is_padded_with_ff_to_a_sector():
    data = bytes(range(256)) * 2214 + b"\x12" * 168  # 566 952 bytes, as v0.69.0
    padded = pad_bin(data)
    assert len(padded) == 569344
    assert padded[: len(data)] == data
    assert set(padded[len(data) :]) == {0xFF}


def test_bin_on_a_sector_boundary_is_unchanged():
    data = b"\x01" * (3 * SECTOR)
    assert pad_bin(data) == data


def test_hex_data_ends_on_a_sector():
    base, data = 0x08000000, bytes(range(256)) * 10 + b"\x42" * 8  # ends at 0x08000A08
    memory = _parse(pad_hex(_hex_file(base, data)))
    assert min(memory) == base
    assert max(memory) == base + SECTOR - 1
    assert bytes(memory[base + i] for i in range(len(data))) == data
    assert {memory[a] for a in range(base + len(data), base + SECTOR)} == {0xFF}


def test_hex_padding_matches_the_padded_bin():
    base, data = 0x08000000, bytes(range(256)) * 9 + b"\x07" * 40
    memory = _parse(pad_hex(_hex_file(base, data)))
    assert bytes(memory[a] for a in sorted(memory)) == pad_bin(data)


def test_hex_padding_goes_before_the_start_and_end_records():
    lines = pad_hex(_hex_file(0x08000000, b"\x55" * 100)).split()
    assert lines[-1] == ":00000001FF"
    assert lines[-2][7:9] == "05"
    assert all(line[7:9] in ("00", "04") for line in lines[:-2])


def test_hex_padding_across_a_64k_segment_gets_an_extended_address():
    base = 0x0800F800
    data = b"\x33" * 0x10  # ends at 0x0800F810, padded up to 0x08010000
    memory = _parse(pad_hex(_hex_file(base, data)))
    assert max(memory) == 0x0800FFFF
    base, data = 0x0800FFF0, b"\x44" * 0x20  # ends at 0x08010010, in the next segment
    text = pad_hex(_hex_file(base, data))
    memory = _parse(text)
    assert max(memory) == 0x08010FFF
    assert ":020000040801F1" in text.split()


def test_hex_on_a_sector_boundary_is_unchanged():
    text = _hex_file(0x08000000, b"\x66" * SECTOR)
    assert pad_hex(text) == text


def test_hex_lines_are_well_formed():
    for line in pad_hex(_hex_file(0x08000000, b"\x77" * 33)).split():
        assert re.fullmatch(r":[0-9A-F]+", line), line


def test_main_pads_both_files_in_place(tmp_path):
    data = b"\x10" * 5000
    binary, intel = tmp_path / "firmware.bin", tmp_path / "firmware.hex"
    binary.write_bytes(data)
    intel.write_text(_hex_file(0x08000000, data))
    main([str(binary), str(intel)])
    assert binary.read_bytes() == pad_bin(data)
    assert len(_parse(intel.read_text())) == 2 * SECTOR
    main([str(binary), str(intel)])  # padding twice changes nothing
    assert binary.read_bytes() == pad_bin(data)
    assert len(_parse(intel.read_text())) == 2 * SECTOR


def test_firmware_build_pads_the_bin_and_the_hex():
    makefile = (REPO / "Makefile").read_text()
    target = makefile.split("\nmicropython-firmware:", 1)[1].split("\n\n", 1)[0]
    assert "scripts/pad_firmware.py" in target
    assert "firmware.bin" in target.split("scripts/pad_firmware.py", 1)[1]
    assert "firmware.hex" in target.split("scripts/pad_firmware.py", 1)[1]
