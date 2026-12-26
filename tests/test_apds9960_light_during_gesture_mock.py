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
        self.gestures_at = 0  # when the gestures were switched on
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
        if reg == ENABLE and buf[0] & GEN and not self._byte(ENABLE) & GEN:
            self.gestures_at = self.now
        if reg == ENABLE and buf[0] & AEN and not self._byte(ENABLE) & AEN:
            # a measurement starts if the gesture engine has not (read on a V1b)
            self.last = self.last or self.now - self.gestures_at < 5
            self.since = self.now
        if reg == ENABLE and not buf[0] & AEN:  # drops the measurement under way (read on a V1b)
            self.last = False
            self._registers[STATUS] = b"\x00"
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
    waits.sort()
    assert waits[-1] <= 500 and waits[-2] <= 200  # the first gesture gets the time to end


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
    for _ in range(2):
        chip.now += 1000
        sensor.red_light()
    chip.now += 1000
    paused = chip.paused

    def failing_sleep(ms):
        raise OSError("bus")

    monkeypatch.setattr(device, "sleep_ms", failing_sleep)
    with pytest.raises(OSError):
        sensor.red_light()
    assert chip.paused == paused + 1
    assert sensor.get_mode() & GEN and sensor.get_gesture_mode()
    assert sensor.get_mode() & AEN


def test_bus_error_when_stopping_the_light_gives_the_gestures_back(sensor, chip, monkeypatch):
    both(sensor, chip)
    chip.held = True
    for _ in range(2):
        chip.now += 1000
        sensor.red_light()
    chip.now += 1000
    write, failed = chip.writeto_mem, []

    def failing_write(addr, reg, buf, **kwargs):
        if reg == ENABLE and not buf[0] & AEN and not failed:
            failed.append(True)
            raise OSError("bus")
        write(addr, reg, buf, **kwargs)

    monkeypatch.setattr(chip, "writeto_mem", failing_write)
    with pytest.raises(OSError):
        sensor.red_light()
    assert failed and sensor.get_mode() & GEN and sensor.get_gesture_mode()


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


def play(sensor, chip, device, monkeypatch, gestures, reads):
    """Read the light `reads` ms after now, with a hand there during the (start, end) of
    `gestures`; the chip runs every 10 ms, as the real one does by itself."""
    origin = chip.now

    def sleep_ms(ms):
        for _ in range(0, ms, 10):
            chip.now += 10
            chip.held = any(a <= chip.now - origin < b for a, b in gestures)
            chip._run()

    monkeypatch.setattr(device, "sleep_ms", sleep_ms)
    values = []
    for at in reads:
        sleep_ms(max(0, origin + at - chip.now))
        values.append((sensor.red_light(), chip.now))
    return values


@pytest.mark.parametrize("gap", [200, 350, 1000, 1900])
@pytest.mark.parametrize("age", [10, 50, 100, 300, 480])
def test_second_gesture_close_to_the_first_is_not_cut(sensor, chip, device, monkeypatch, gap, age):
    both(sensor, chip)
    second = 350 + gap
    play(
        sensor,
        chip,
        device,
        monkeypatch,
        [(100, 350), (second, second + 490)],
        [200, second + age],
    )
    assert chip.paused == 0


@pytest.mark.parametrize("age", [10, 50, 300])
def test_gesture_after_a_long_hold_is_not_cut(sensor, chip, device, monkeypatch, age):
    both(sensor, chip)
    gestures = [(0, 4100), (4500, 4900)]
    play(sensor, chip, device, monkeypatch, gestures, [1000, 2000, 3000, 4000])
    paused = chip.paused
    play(sensor, chip, device, monkeypatch, [(0, 60), (450, 850)], [450 + age])
    assert paused and chip.paused == paused


def test_slow_loop_over_a_held_sensor_waits_long_only_once(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    reads = list(range(1000, 30000, 2500))
    values = play(sensor, chip, device, monkeypatch, [(100, 60000)], reads)
    spent = [end - at for (_, end), at in zip(values, reads)]
    assert max(b - spent[1] for b in spent[1:]) <= 20
    assert spent[0] - spent[1] >= 300  # only the first one leaves a gesture the time to end


@pytest.mark.parametrize("leaves", range(300, 700, 10))
def test_hand_leaving_during_the_first_reading_never_gives_an_unmeasured_light(
    sensor, chip, device, monkeypatch, leaves
):
    sensor.enable_gesture_sensor(False)
    chip.now = 5000
    chip.held = True
    ((value, _),) = play(sensor, chip, device, monkeypatch, [(-1, leaves)], [0])
    assert value >= 5000


def test_gesture_long_after_a_gain_change_has_time_to_end(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    play(sensor, chip, device, monkeypatch, [(0, 6000)], [1000, 5000])
    paused = chip.paused
    sensor.set_ambient_light_gain(3)
    play(sensor, chip, device, monkeypatch, [(20000, 20400)], [20050])
    assert paused and chip.paused == paused


def test_channels_read_as_a_gesture_ends_share_one_measurement(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    play(sensor, chip, device, monkeypatch, [(600, 900)], [650])  # waits for the end
    start = chip.now
    sensor.green_light()
    sensor.blue_light()
    assert chip.now == start and chip.paused == 0


def test_light_read_just_after_a_hold_is_a_new_measurement(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    start = chip.now
    values = play(sensor, chip, device, monkeypatch, [(100, 9000)], [1000, 9020])
    assert values[1][0] >= start + 9000


def test_light_unread_for_a_week_is_measured_again(sensor, chip, device, monkeypatch):
    period = 1 << 30  # ticks_ms() wraps: ticks_diff() is negative after half of it
    monkeypatch.setattr(device, "ticks_ms", lambda: chip.now % period)
    monkeypatch.setattr(
        device, "ticks_diff", lambda a, b: (a - b + period // 2) % period - period // 2
    )
    both(sensor, chip)
    chip.held = True
    chip.now += 5000
    sensor.red_light()
    paused = chip.paused
    chip.now += 7 * 86400 * 1000
    chip.since = chip.now  # the fake stores its times on 16 bits
    monkeypatch.setattr(device, "sleep_ms", lambda ms: setattr(chip, "now", chip.now + ms))
    monkeypatch.setattr(chip, "_run", lambda: None)
    sensor._wait_light = lambda *a: True
    start = chip.now
    sensor.red_light()
    assert chip.paused == paused + 1 and chip.now - start < 1000


@pytest.mark.parametrize("hold", [600, 2000, 10000])
def test_light_read_just_after_an_unseen_gesture_is_recent(
    sensor, chip, device, monkeypatch, hold
):
    both(sensor, chip)
    start = chip.now
    gestures = [(100, 100 + hold), (hold + 140, hold + 440)]
    values = play(sensor, chip, device, monkeypatch, gestures, [hold + 120, hold + 170])
    assert all(value >= start + hold for value, _ in values)
    assert chip.paused == 0


def test_short_unseen_gesture_leaves_a_light_under_half_a_second_old(
    sensor, chip, device, monkeypatch
):
    both(sensor, chip)
    gestures = [(a, a + 300) for a in range(50, 20000, 400)]  # between the readings
    values = play(sensor, chip, device, monkeypatch, gestures, range(400, 20000, 400))
    assert max(end - value for value, end in values) <= 700


def test_loop_with_nothing_in_front_never_waits(sensor, chip, device, monkeypatch):
    both(sensor, chip)
    values = play(sensor, chip, device, monkeypatch, [], range(20, 5000, 20))
    assert [end for _, end in values] == list(
        range(values[0][1], values[0][1] + 20 * len(values), 20)
    )
    assert max(end - value for value, end in values) <= 2 * MEASURE_MS


def test_light_without_gestures_never_waits_nor_reads_more(sensor, chip):
    sensor.enable_light_sensor(False)
    chip.now += 1000
    sensor.red_light()
    chip.clear_read_log()
    start = chip.now
    sensor.red_light()
    assert chip.now == start
    assert chip.get_read_log() == [ENABLE, RED, RED + 1]
