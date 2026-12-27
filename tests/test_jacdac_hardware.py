"""Bench tests of the jacdac library on a board, a STeaMi by default, with Jacdac modules plugged in.

Run: python -m pytest tests/test_jacdac_hardware.py --port /dev/ttyACM0 -v -s
The board runs the .py sources of lib/jacdac, mounted with mpremote, or the library
installed on it (options in tests/runner/jacdac_board.py). A test
whose module is not on the bench is skipped. The ring is always switched off.
"""

import random
import sys

import pytest

from tests.fake_machine.jacdac_line import cleanup_jacdac, load_jacdac
from tests.runner.jacdac_board import JacdacBoard

LIGHT_LEVEL = 0x17DC9A1C
LED = 0x1609D4F0
BUTTON = 0x1473A263
ROTARY = 0x10FA29C9
POTENTIOMETER = 0x1F274746
MAGNETIC_FIELD_LEVEL = 0x12FE180F
TEMPERATURE = 0x1421BAC7
DISTANCE = 0x141A6B8A
ACCELEROMETER = 0x1F140409
RELAY = 0x183FE656
VIBRATION_MOTOR = 0x183FC4A2
SERVO = 0x12FC9103
LED_STRIP = 0x126F00E0
POWER = 0x1FA4C95A

pytestmark = pytest.mark.hardware


@pytest.fixture(scope="module")
def bench(board):
    """Service classes announced by each device on the bus, read once."""
    script = (
        "import jacdac\n"
        "bus = jacdac.get_bus()\n"
        "result = [[d.id.hex(), list(d.services)] for d in bus.devices()]\n"
    )
    return {dev: set(classes) for dev, classes in board.run(script)}


@pytest.fixture(scope="module")
def board(request):
    return JacdacBoard.from_options(request.config)


def _has(bench, service_class):
    return any(service_class in classes for classes in bench.values())


def test_discovery_finds_the_bench_modules_hardware(bench):
    print("Jacdac devices:", bench)
    assert bench, "no Jacdac module announced within the discovery wait"


def test_light_level_hardware(bench, board):
    if not _has(bench, LIGHT_LEVEL):
        pytest.skip("no Light Sensor on the bench")
    script = "from jacdac import LightSensor\nresult = LightSensor().light_level()\n"
    level = board.run(script)
    assert 0 <= level <= 100


def test_keycap_button_hardware(bench, board):
    if not any(BUTTON in c and ROTARY not in c for c in bench.values()):
        pytest.skip("no Keycap Button on the bench")
    script = (
        "from jacdac import KeycapButton\n"
        "button = KeycapButton()\n"
        "result = [button.is_connected(), button.is_pressed(), button.was_pressed()]\n"
    )
    result = board.run(script)
    assert result == [True, False, False]  # nobody presses it during the test


def test_rotary_button_hardware(bench, board):
    if not _has(bench, ROTARY):
        pytest.skip("no Rotary Button on the bench")
    script = (
        "from jacdac import RotaryButton\n"
        "knob = RotaryButton()\n"
        "result = [knob.is_connected(), type(knob.position()) is int, knob.is_pressed()]\n"
    )
    result = board.run(script)
    assert result == [True, True, False]  # nobody touches it during the test


def test_slider_hardware(bench, board):
    if not _has(bench, POTENTIOMETER):
        pytest.skip("no Slider on the bench")
    script = "from jacdac import Slider\nresult = Slider().position()\n"
    position = board.run(script)
    assert 0 <= position <= 100


def test_magnet_sensor_hardware(bench, board):
    if not _has(bench, MAGNETIC_FIELD_LEVEL):
        pytest.skip("no Magnet Sensor on the bench")
    script = (
        "from jacdac import MagnetSensor\n"
        "sensor = MagnetSensor()\n"
        "result = [sensor.strength(), sensor.is_detected()]\n"
    )
    strength, detected = board.run(script)
    assert 0 <= strength < 20  # no magnet near the sensor during the test
    assert detected is False


def test_env_sensor_hardware(bench, board):
    if not _has(bench, TEMPERATURE):
        pytest.skip("no Env Sensor on the bench")
    script = (
        "from jacdac import EnvSensor\n"
        "sensor = EnvSensor()\n"
        "result = [sensor.temperature(), sensor.humidity()]\n"
    )
    temperature, humidity = board.run(script)
    assert 5 < temperature < 45
    assert 5 < humidity < 95


def test_ultrasonic_sensor_hardware(bench, board):
    if not _has(bench, DISTANCE):
        pytest.skip("no Ultrasonic Sensor on the bench")
    script = "from jacdac import UltrasonicSensor\nresult = UltrasonicSensor().distance()\n"
    assert 0 <= board.run(script) < 1000


def _read_by_name(board, name, cls, method):
    """Reading of the module that jacdac.devices() calls `name`; skips when there is none.

    The services are not enough: a KittenBot Light Sensor has the one of the Solar Sensor, and
    an Ultrasonic Sensor the one of the Sonar Sensor. The class takes the first free module, so
    objects are made until one of them holds the right module.
    """
    script = (
        "import jacdac\n"
        "names = dict(jacdac.devices())\n"
        "result = 'absent'\n"
        "for number in range(len(names)):\n"
        f"    sensor = jacdac.{cls}(number)\n"
        f"    if names.get(sensor.device_id()) == {name!r}:\n"
        f"        result = sensor.{method}()\n"
        "        break\n"
    )
    result = board.run(script)
    if result == "absent":
        pytest.skip(f"no {name} on the bench")
    return result


def test_moisture_sensor_hardware(board):
    value = _read_by_name(board, "Moisture Sensor", "MoistureSensor", "moisture")
    assert 0 <= value <= 100  # 0 may be a true reading, in dry air


def test_solar_sensor_hardware(board):
    value = _read_by_name(board, "Solar Sensor", "SolarSensor", "light_level")
    assert 0 < value <= 100  # in a lit room


def test_sonar_sensor_hardware(board):
    value = _read_by_name(board, "Sonar Sensor", "SonarSensor", "distance")
    assert 0 < value < 1000  # with an obstacle in front


def test_ph_sensor_hardware(board):
    value = _read_by_name(board, "pH Sensor", "PhSensor", "ph")
    assert 0 <= value <= 14  # nan, or a reading out of the scale of pH, fails


def test_line_sensor_hardware(board):
    values = _read_by_name(board, "Line Sensor", "LineSensor", "read")
    assert len(values) == 3
    assert all(0 <= value <= 100 for value in values)


def test_accelerometer_hardware(bench, board):
    if not _has(bench, ACCELEROMETER):
        pytest.skip("no Accelerometer on the bench")
    script = "from jacdac import Accelerometer\nresult = Accelerometer().strength()\n"
    strength = board.run(script)
    assert strength == pytest.approx(1, abs=0.2)  # at rest, only gravity


def test_relay_hardware(bench, board):
    if not _has(bench, RELAY):
        pytest.skip("no Relay on the bench")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import Relay\n"
        "relay = Relay()\n"
        "try:\n"
        "    relay.on()\n"
        "    sleep_ms(200)\n"
        "    closed = relay.is_on()\n"
        "finally:\n"
        "    relay.off()\n"
        "sleep_ms(200)\n"
        "result = [closed, relay.is_on()]\n"
    )
    assert board.run(script) == [True, False]


def test_haptic_hardware(bench, board):
    if not _has(bench, VIBRATION_MOTOR):
        pytest.skip("no Haptic Output on the bench")
    script = (  # the vibration itself is for the tester to feel
        "from time import sleep_ms\n"
        "from jacdac import Haptic\n"
        "haptic = Haptic()\n"
        "haptic.vibrate(400)\n"
        "sleep_ms(1000)\n"
        "result = haptic.is_connected()\n"
    )
    assert board.run(script) is True


def test_servo_outputs_hardware(bench, board):
    if not _has(bench, SERVO):
        pytest.skip("no Servo module on the bench")
    script = (  # the movement itself is for the tester to see
        "from time import sleep_ms\n"
        "from jacdac import Servo\n"
        "servos = Servo(output=1), Servo(output=2)\n"
        "for angle in (0, 90):\n"
        "    for servo in servos:\n"
        "        servo.set_angle(angle)\n"
        "    sleep_ms(800)\n"
        "result = [servo._services[0]._index for servo in servos]\n"
    )
    assert board.run(script) == [1, 2]


def test_strip_hardware(bench, board):
    if not _has(bench, LED_STRIP):
        pytest.skip("no RGB Strip on the bench")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RgbStrip\n"
        "strip = RgbStrip()\n"
        "try:\n"
        "    strip.fill((0, 0, 255))\n"
        "    sleep_ms(500)\n"
        "    result = strip.num_pixels()\n"
        "finally:\n"
        "    strip.clear()\n"
    )
    assert board.run(script) > 0


def test_power_module_hardware(bench, board):
    if not _has(bench, POWER):
        pytest.skip("no Power module on the bench")
    script = "from jacdac import PowerModule\nresult = PowerModule().status()\n"
    assert board.run(script) == "POWERING"


def test_choose_gives_up_after_the_delay_hardware(bench, board):
    if not any(BUTTON in c and ROTARY not in c for c in bench.values()):
        pytest.skip("no Keycap Button on the bench")
    script = (
        "from jacdac import KeycapButton\n"
        "button = KeycapButton.choose('nobody presses', timeout_ms=1500)\n"
        "result = button.is_connected()\n"
    )
    assert board.run(script) is False


def test_ring_pixels_and_clear_hardware(bench, board):
    if not _has(bench, LED):
        pytest.skip("no RGB ring on the bench")
    script = (
        "from time import sleep_ms\n"
        "from jacdac import RgbRing\n"
        "ring = RgbRing()\n"
        "try:\n"
        "    ring.fill((0, 0, 255))\n"
        "    sleep_ms(500)\n"
        "    result = ring.num_pixels()\n"
        "finally:\n"
        "    ring.clear()\n"
    )
    assert board.run(script) > 0


def test_native_functions_match_the_reference_hardware(board):
    board.need_stm32_port()
    rng = random.Random(772)
    buffers = [bytes(rng.randrange(256) for _ in range(rng.randrange(13, 81))) for _ in range(100)]
    reference = load_jacdac(native=False)
    port = sys.modules["jacdac_port_stm32wb"]
    try:
        buffers += [
            reference.pack_frame(
                bytes(rng.randrange(256) for _ in range(8)), 0, 1, 0x101, bytes(n)
            )
            for n in range(0, 40, 4)
        ]
        expected = [[port.crc16(b, 0, len(b)), port.frame_end(b, 0, len(b))] for b in buffers]
    finally:
        cleanup_jacdac()
    script = (
        "from jacdac_native import crc16, frame_end\n"
        f"buffers = [bytes.fromhex(h) for h in {[b.hex() for b in buffers]!r}]\n"
        "result = [[crc16(b, 0, len(b)), frame_end(b, 0, len(b))] for b in buffers]\n"
    )
    assert board.run(script) == expected


def test_a_poll_with_nothing_new_leaves_the_heap_alone_hardware(board):
    """MicroPython takes the frame of a function from the heap above 11 words, and gives it
    back at the end: the heap is read from inside the poll, in the place of UART.any()."""
    board.need_stm32_port()  # the fake UART below is the one of a byte port
    script = (
        "import gc, jacdac\n"
        "class Uart:\n"
        "    def any(self):\n"
        "        global inside\n"
        "        inside = gc.mem_alloc()\n"
        "        return 0\n"
        "port = jacdac._port.Port()\n"
        "port._uart = Uart()\n"
        "bus = jacdac.Bus(port)\n"
        "gc.disable()\n"
        "result = []\n"
        "for _ in range(5):\n"
        "    before = gc.mem_alloc()\n"
        "    port._uart.any()\n"
        "    alone = inside - before\n"
        "    before = gc.mem_alloc()\n"
        "    bus.poll()\n"
        "    result.append(inside - before - alone)\n"
        "gc.enable()\n"
        "result = result[1:]\n"
    )
    assert board.run(script) == [0] * 4
