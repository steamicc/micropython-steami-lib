"""STeaMi board detection and function classes.

Names are loaded on first use, so that a program only spends RAM on the
functions it imports: ``from steami import Temperature`` loads the board,
the constants, the shared handle and ``steami.temperature``, and nothing more.
"""

_SUBMODULES = {
    "Steami": "board",
    "Release": "const",
    "Chip": "const",
    "Function": "const",
    "Status": "const",
    "Origin": "const",
    "Vector": "const",
    "PAD_P24": "const",
    "PAD_P25": "const",
    "PAD_P28": "const",
    "PAD_P29": "const",
    "Temperature": "temperature",
    "Humidity": "humidity",
    "Pressure": "pressure",
    "Distance": "distance",
    "Battery": "battery",
    "Accelerometer": "accelerometer",
    "Gyroscope": "gyroscope",
    "Magnetometer": "magnetometer",
    "Compass": "compass",
    "Light": "light",
    "Proximity": "proximity",
    "Color": "color",
    "Gesture": "gesture",
    "Buttons": "buttons",
    "Led": "led",
    "Pad": "pad",
    "UsbFile": "usb_file",
    "Screen": "screen",
    "Microphone": "microphone",
    "Radio": "radio",
    "key_from_text": "keys",
    "tone": "buzzer",
    "no_tone": "buzzer",
}


def __getattr__(name: str) -> "LazyName":
    module = _SUBMODULES.get(name)
    if module is None:
        raise AttributeError(name)
    value = getattr(__import__("steami." + module, None, None, (name,)), name)
    globals()[name] = value
    return value
