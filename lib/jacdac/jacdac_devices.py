# jacdac.devices(): the modules on the bus, by name. Loaded on first use.
from jacdac import CONTROL, get_bus

_NAMES = {
    926152985: "Keycap Button",
    984959466: "Rotary Button",
    1054684252: "Slider",
    973683863: "Light Sensor",
    1017391393: "Light Sensor",
    881631743: "Magnet Sensor",
    1018441315: "Magnet Sensor",
    924243657: "RGB Ring",
    946180442: "RGB Ring",
    1031216668: "Accelerometer",
    998683858: "Env Sensor",
    837852806: "Haptic",
    1015787249: "Power",
    830413461: "Relay",
    1033734884: "RGB Strip",
    918447378: "Servo",
    983895657: "Ultrasonic Sensor",
    870361737: "Moisture Sensor",
    1005257879: "Solar Sensor",
    926591985: "Sonar Sensor",
    932148851: "Dial Button",
    1064434129: "Touch Sensor",
    1054009247: "LED Lights",
    1000568338: "Line Sensor",
}
_products = {}  # device id -> product identifier, read once


def devices() -> list[tuple[str, str]]:
    bus = get_bus()
    bus.poll()
    listing = []
    for device in bus.devices():
        product = _products.get(device.id)
        if product is None:
            reply = bus.get(device, CONTROL, 0x181)
            if reply and len(reply) >= 4:
                product = reply[0] | reply[1] << 8 | reply[2] << 16 | reply[3] << 24
                _products[device.id] = product
        name = _NAMES.get(product)
        if name is None:
            classes = " ".join("{:08x}".format(c) for c in device.services)
            name = "{} {}".format(product if product is not None else "?", classes)
        print(device.id.hex(), name)  # noqa: T201 (the listing asked for)
        listing.append((device.id.hex(), name))
    return listing
