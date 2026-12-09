"""The GATT server of FakeBLE, used by the Bluetooth thermometer block of Vittascience."""

from tests.fake_machine import bluetooth as fake_bt


def test_gatt_server_registers_and_stores_values():
    ble = fake_bt.FakeBLE()
    bt = fake_bt.module(ble)
    ble.active(True)
    service = (bt.UUID(0x181A), ((bt.UUID(0x2A6E), bt.FLAG_READ | bt.FLAG_NOTIFY),))
    ((handle,),) = ble.gatts_register_services((service,))
    assert ble.gatts_read(handle) == b""
    ble.gatts_write(handle, bytes((0x35, 0x0A)))
    assert ble.gatts_read(handle) == bytes((0x35, 0x0A))
    assert ble.services == (
        (bt.UUID(0x181A), ((bt.UUID(0x2A6E), bt.FLAG_READ | bt.FLAG_NOTIFY),)),
    )


def test_handles_are_distinct_across_characteristics():
    ble = fake_bt.FakeBLE()
    bt = fake_bt.module(ble)
    ble.active(True)
    chars = ((bt.UUID(1), bt.FLAG_READ), (bt.UUID(2), bt.FLAG_WRITE))
    ((a, b),) = ble.gatts_register_services(((bt.UUID(0x1234), chars),))
    assert a != b


def test_advertise_accepts_scan_response():
    ble = fake_bt.FakeBLE()
    ble.active(True)
    ble.gap_advertise(250000, adv_data=b"\x02\x01\x06", resp_data=b"\x03\x09ab", connectable=True)
    assert ble.advertising == (250000, b"\x02\x01\x06", True)
