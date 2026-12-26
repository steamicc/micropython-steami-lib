"""Mock tests: the light of the APDS-9960 while an object holds its gesture engine."""

import pytest

from tests.fake_machine.i2c import FakeI2C
from tests.runner.executor import cleanup_driver, load_driver_mock

ENABLE, STATUS, GCONF4, RED = 0x80, 0x93, 0xAB, 0x96
LIGHT = range(0x94, 0x9C)
AVALID, AEN, GEN, GMODE = 0x01, 0x02, 0x40, 0x01
MEASURE_MS = 150  # between a reading and the next measurement, read on a V1b


class Chip(FakeI2C):
    """An APDS-9960 under a light that changes: the red value is the time of its measurement.

    `held`: something stays in front of it, the gesture engine never stops by itself. The
    measurement under way when the engine starts still ends, and AVALID then stays set.
    `measures` False: a chip that never measures.
    """

    def __init__(self):
        super().__init__(registers={0x92: 0xAB}, address=0x39)
        self.now = 0
        self.held = False
        self.measures = True
        self.since = 0  # start of the current measurement
        self.last = False  # a measurement was under way when the gesture engine started
        self.paused = 0  # how many times the gestures were switched off

    def sleep_ms(self, ms):
        self.now += ms

    def _byte(self, reg):
        return self._registers.get(reg, b"\x00")[0]

    def _run(self):
        enable = self._byte(ENABLE)
        if enable & GEN:
            self._registers[GCONF4] = bytes([GMODE if self.held else 0])
        blocked = self._byte(GCONF4) & GMODE
        if not enable & AEN or (blocked and not self.last):
            self.since = self.now
            return
        if self.measures and self.now - self.since >= MEASURE_MS:
            end = self.since + MEASURE_MS if blocked else self.now
            self.since = self.now
            self._registers[STATUS] = bytes([AVALID])
            self._registers[RED] = bytes([end & 0xFF])
            self._registers[RED + 1] = bytes([end >> 8])
            self.last = False
        if not blocked:
            self.last = True

    def readfrom_mem(self, addr, reg, nbytes, *, addrsize=8):
        self._run()
        data = super().readfrom_mem(addr, reg, nbytes, addrsize=addrsize)
        if reg in LIGHT:
            self._registers[STATUS] = b"\x00"  # reading the light clears AVALID
        return data

    def writeto_mem(self, addr, reg, buf, *, addrsize=8):
        self._run()
        if reg == ENABLE and self._byte(ENABLE) & GEN and not buf[0] & GEN:
            self.paused += 1
        super().writeto_mem(addr, reg, buf, addrsize=addrsize)


@pytest.fixture
def chip():
    return Chip()


@pytest.fixture
def device():
    module, _ = load_driver_mock("apds9960", None)
    yield module
    cleanup_driver("apds9960")


@pytest.fixture
def sensor(chip, device, monkeypatch):
    monkeypatch.setattr(device, "sleep_ms", chip.sleep_ms)
    monkeypatch.setattr(device, "ticks_ms", lambda: chip.now)
    monkeypatch.setattr(device, "ticks_diff", lambda a, b: a - b)
    return device.uAPDS9960(chip)


def both(sensor, chip):
    sensor.enable_light_sensor(False)
    sensor.enable_gesture_sensor(False)
    chip.now += 1000
    sensor.red_light()


def test_held_light_is_measured_again(sensor, chip):
    both(sensor, chip)
    chip.held = True
    chip.now += 5000
    asked = chip.now
    assert sensor.red_light() >= asked
    assert sensor.get_mode() & GEN and sensor.get_gesture_mode()  # the gestures run again


def test_measurement_ended_after_the_pause_is_not_taken_for_a_new_one(sensor, chip):
    both(sensor, chip)
    chip.held = True
    for _ in range(3):
        chip.now += 5000
        asked = chip.now
        assert sensor.red_light() >= asked


def test_loop_over_a_held_sensor_gets_fresh_light_without_long_waits(sensor, chip):
    both(sensor, chip)
    chip.held = True
    waits = []
    for _ in range(100):
        chip.now += 20
        start = chip.now
        value = sensor.red_light()
        waits.append(chip.now - start)
        assert chip.now - value <= 700
    assert max(waits) <= 200


def test_red_green_blue_come_from_one_measurement(sensor, chip):
    both(sensor, chip)
    chip.held = True
    chip.now += 5000
    for read in (sensor.red_light, sensor.green_light, sensor.blue_light):
        read()
    assert chip.paused == 1


def test_short_gesture_is_not_interrupted(sensor, chip):
    both(sensor, chip)
    chip.held = True
    for _ in range(20):  # 400 ms
        chip.now += 20
        sensor.red_light()
    chip.held = False
    chip.now += 200
    sensor.red_light()
    assert chip.paused == 0


def test_gesture_begun_long_after_a_reading_has_time_to_end(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    chip.now += 60000
    chip.held = True
    end = chip.now + 300

    def sleep_ms(ms):
        chip.now += ms
        chip.held = chip.now < end

    monkeypatch.setattr(device, "sleep_ms", sleep_ms)
    assert sensor.red_light() >= end
    assert chip.paused == 0


def test_light_switched_on_by_the_reading_while_held(sensor, chip):
    chip.held = True
    sensor.enable_gesture_sensor(False)
    assert sensor.red_light() > 0
    assert sensor.get_mode() & GEN


def test_silent_chip_raises_and_gets_its_gestures_back(sensor, chip):
    both(sensor, chip)
    chip.held, chip.measures = True, False
    chip.now += 5000
    with pytest.raises(OSError):
        sensor.red_light()
    assert sensor.get_mode() & GEN and sensor.get_gesture_mode()


def test_bus_error_during_the_pause_gives_the_gestures_back(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    chip.held = True
    sensor.red_light()
    chip.now += 1000

    def failing_sleep(ms):
        raise OSError("bus")

    monkeypatch.setattr(device, "sleep_ms", failing_sleep)
    with pytest.raises(OSError):
        sensor.red_light()
    assert chip.paused == 1
    assert sensor.get_mode() & GEN and sensor.get_gesture_mode()


@pytest.mark.parametrize("light_age", [100, 1000])
def test_second_gesture_has_time_to_end_too(sensor, chip, device, monkeypatch, light_age):
    both(sensor, chip)
    end = 0

    def sleep_ms(ms):
        chip.now += ms
        chip.held = chip.now < end

    monkeypatch.setattr(device, "sleep_ms", sleep_ms)
    chip.now += light_age
    for _ in range(3):
        chip.held, end = True, chip.now + 300
        sensor.red_light()
        chip.held = False
        chip.now += 10000
    assert chip.paused == 0


@pytest.mark.parametrize("period", range(50, 650, 50))
def test_gesture_shorter_than_half_a_second_is_never_cut(device, monkeypatch, period):
    for phase in range(0, period, 10):
        chip = Chip()
        begin = 1000 + period + phase

        def sleep_ms(ms, chip=chip, begin=begin):
            chip.now += ms
            chip.held = begin <= chip.now < begin + 480

        monkeypatch.setattr(device, "sleep_ms", sleep_ms)
        monkeypatch.setattr(device, "ticks_ms", lambda chip=chip: chip.now)
        monkeypatch.setattr(device, "ticks_diff", lambda a, b: a - b)
        sensor = device.uAPDS9960(chip)
        both(sensor, chip)
        for _ in range(12):
            sleep_ms(period)
            sensor.red_light()
        assert chip.paused == 0, phase


def test_reading_after_a_gain_change_is_a_new_measurement(sensor, chip):
    both(sensor, chip)
    chip.held = True
    chip.now += 5000
    sensor.red_light()
    sensor.set_ambient_light_gain(3)
    changed = chip.now
    assert sensor.red_light() > changed


def test_gesture_long_after_a_gain_change_has_time_to_end(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    chip.held = True
    chip.now += 5000
    sensor.red_light()  # a long hold: the gestures are paused once
    sensor.set_ambient_light_gain(3)
    chip.now += 20000
    paused, end = chip.paused, chip.now + 300

    def sleep_ms(ms):
        chip.now += ms
        chip.held = chip.now < end

    monkeypatch.setattr(device, "sleep_ms", sleep_ms)
    sensor.red_light()
    assert chip.paused == paused


def test_light_without_gestures_never_waits_nor_reads_more(sensor, chip):
    sensor.enable_light_sensor(False)
    chip.now += 1000
    sensor.red_light()
    chip.clear_read_log()
    start = chip.now
    sensor.red_light()
    assert chip.now == start
    assert chip.get_read_log() == [ENABLE, RED, RED + 1]
