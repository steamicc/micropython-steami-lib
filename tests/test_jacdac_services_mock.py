"""The generated parts of the Jacdac drivers (scripts/jacdac_services.py)."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "jacdac_services.py"
_spec = importlib.util.spec_from_file_location("jacdac_services", SCRIPT)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)

CATALOGUE = json.loads(script.EXCERPT.read_text())
TABLE = json.loads(script.TABLE.read_text())


def _service(pack_format, unit=None):
    field = {"name": "_", "storage": 2}
    if unit:
        field["unit"] = unit
    packet = {
        "kind": "ro",
        "name": "level",
        "identifier": 0x101,
        "packFormat": pack_format,
        "fields": [field],
    }
    return {"name": "x", "shortId": "x", "classIdentifier": 0x12345678, "packets": [packet]}


def _decode(pack_format, reply, unit=None, **choices):
    """What the generated method gives for a reply."""
    reading = {"service": "x", "register": "level", "class": "XService", **choices}
    lines = script.reading_class({"services": [_service(pack_format, unit)]}, reading)
    names = {"Service": object, "NAN": None}
    exec("from struct import unpack\n" + "\n".join(lines), names)
    service = names["XService"]()
    service.get = lambda reg: reply if reg == 0x101 else None
    return service.level()


def test_drivers_are_up_to_date_mock():
    assert script.stale(CATALOGUE, TABLE) == {}, "run scripts/jacdac_services.py"


def test_an_edited_block_is_stale_mock(tmp_path):
    for source in script.LIB.glob("jacdac*.py"):
        (tmp_path / source.name).write_text(source.read_text())
    slider = tmp_path / "jacdac_slider.py"
    good = slider.read_text()
    slider.write_text(good.replace("0x101", "0x102"))
    assert script.stale(CATALOGUE, TABLE, tmp_path) == {slider: good}


def test_a_block_the_table_does_not_name_mock():
    table = copy.deepcopy(TABLE)
    table["readings"] = [r for r in table["readings"] if r["service"] != "potentiometer"]
    with pytest.raises(ValueError, match=r"jacdac_slider\.py"):
        script.stale(CATALOGUE, table)


@pytest.mark.parametrize("text", ["", script.BEGIN, script.END + "\n" + script.BEGIN])
def test_markers_are_needed_mock(text):
    with pytest.raises(ValueError, match="markers"):
        script.replaced(text, "")


@pytest.mark.parametrize(
    ("pack_format", "unit", "reply", "choices", "value"),
    [
        ("u0.16", "/", b"\xff\xff", {"scale": 100}, 100),
        ("u0.16", "/", b"\xff\xff", {}, 1),
        ("i1.15", "/", b"\x01\x80", {}, -1),
        ("i1.15", "/", b"\x01\x80", {"absolute": True, "scale": 100}, 100),
        ("i22.10", "°C", b"\x00\xec\xff\xff", {}, -5),
        ("u16.16", "m", b"\x00\x80\x00\x00", {"scale": 100}, 50),
        ("i32", None, b"\xfe\xff\xff\xff", {}, -2),
        ("u16", None, b"\x01\x02", {}, 513),
        ("u8", None, b"\x07", {}, 7),
    ],
)
def test_formats_mock(pack_format, unit, reply, choices, value):
    assert _decode(pack_format, reply, unit, **choices) == pytest.approx(value)
    assert _decode(pack_format, reply[:-1], unit, **choices) is None


@pytest.mark.parametrize("pack_format", ["b", "u16 u16", "i8", "u64", "r: u8"])
def test_other_formats_are_refused_mock(pack_format):
    with pytest.raises(ValueError, match="XService"):
        _decode(pack_format, b"")


def test_table_is_written_back_the_same_mock():
    assert script.dump_table(TABLE) == script.TABLE.read_text()


def _new(services, products=(42,), table=None):
    device = {"name": "Level Sensor", "company": "Maker", "productIdentifiers": list(products)}
    device["services"] = [s["classIdentifier"] for s in services]
    table = table or {"readings": [], "products": {"7": None}}
    return script.new_reading("LevelSensor", products[0], services, [device], table)


def test_new_sensor_mock():
    device, reading, size = _new([_service("u0.16", "/")])
    assert reading == {
        "service": "x",
        "register": "level",
        "class": "XService",
        "file": "jacdac_levelsensor.py",
        "scale": 100,
    }
    text = script.skeleton("LevelSensor", device, reading, size)
    assert "unpack" not in text
    assert "from struct import unpack" in script.skeleton("LevelSensor", device, reading, 4)
    block = script.blocks(
        {"services": [_service("u0.16", "/")], "devices": []},
        {"readings": [reading], "products": {}},
    )["jacdac_levelsensor.py"]
    whole = script.replaced(text, block)
    compile(whole, "jacdac_levelsensor.py", "exec")
    assert '_NAME = "Level sensor"' in whole


def test_new_sensor_that_is_not_simple_mock():
    simple = _service("u0.16", "/")
    with pytest.raises(ValueError, match="several services"):
        _new([simple, simple])
    with pytest.raises(ValueError, match="single-value"):
        _new([_service("u16 u16")])
    with pytest.raises(ValueError, match="already named"):
        _new([simple], (7,))
    _, reading, _ = _new([simple])
    with pytest.raises(ValueError, match="import it"):
        _new([simple], table={"readings": [reading], "products": {}})
