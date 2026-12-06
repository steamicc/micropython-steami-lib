"""Mock tests of the first acceleration read after the ISM330DL constructor.

The ISM330DL keeps its output registers when the MCU restarts and after
SW_RESET: until it takes its first sample at the new configuration (one
period, about 10 ms at 104 Hz), OUTX_L_XL..OUTZ_H_XL hold the last sample
of the previous program. The steami layer runs the accelerometer at +-8 g,
so a previous program can leave a +-8 g sample there; read with the +-2 g
sensitivity of the constructor, 1 g comes out as 0.25 g.

The Arduino driver waits 20 ms at the end of SteamiISM330DL::begin()
(https://github.com/steamicc/arduino-steami-lib/blob/main/lib/ism330dl/src/SteamiISM330DL.cpp);
the constructor must do the same.
"""

import math

import pytest

from tests.runner.executor import cleanup_driver, load_driver_mock

ADDR = 0x6B

WHO_AM_I = 0x0F
CTRL1_XL = 0x10
CTRL2_G = 0x11
CTRL3_C = 0x12
STATUS_REG = 0x1E
OUTX_L_XL = 0x28

SW_RESET = 0x01
IF_INC = 0x04
CTRL1_XL_8G_104HZ = 0x4C  # what steami.Accelerometer writes

# FS_XL bits -> LSB per g (datasheet: 0.061, 0.488, 0.122, 0.244 mg/LSB)
LSB_PER_G = {0b00: 16384, 0b01: 2048, 0b10: 8192, 0b11: 4096}
ODR_HZ = {0x1: 12.5, 0x2: 26, 0x3: 52, 0x4: 104, 0x5: 208, 0x6: 416}


class FakeISM330DL:
    """Register model of the ISM330DL lying flat, seen as an I2C bus.

    The output registers keep the sample of the previous program until one
    sample period has passed since the accelerometer was turned on; then
    they hold 1 g on z at the configured range. Time only moves with the
    driver's sleep_ms() calls.
    """

    def __init__(self, ctrl1_xl=CTRL1_XL_8G_104HZ):
        self.now_ms = 0.0
        self.regs = bytearray(0x80)
        self.regs[WHO_AM_I] = 0x6A
        self.regs[CTRL3_C] = IF_INC
        self.regs[CTRL1_XL] = ctrl1_xl
        self._started_ms = None
        self._store_one_g()  # the last sample of the previous program

    def sleep_ms(self, ms):
        self.now_ms += ms

    def _store_one_g(self):
        z = LSB_PER_G[(self.regs[CTRL1_XL] >> 2) & 0x03]
        self.regs[OUTX_L_XL : OUTX_L_XL + 6] = bytes([0, 0, 0, 0, z & 0xFF, z >> 8])

    def _sample(self):
        odr = self.regs[CTRL1_XL] >> 4
        if self._started_ms is None or odr not in ODR_HZ:
            return
        if self.now_ms - self._started_ms >= 1000 / ODR_HZ[odr]:
            self._store_one_g()

    def _read(self, reg, nbytes):
        self._sample()
        return bytes(self.regs[reg : reg + nbytes])

    def readfrom_mem(self, addr, reg, nbytes, *, addrsize=8):
        assert addr == ADDR
        return self._read(reg, nbytes)

    def readfrom_mem_into(self, addr, reg, buf, *, addrsize=8):
        assert addr == ADDR
        buf[:] = self._read(reg, len(buf))

    def writeto_mem(self, addr, reg, buf, *, addrsize=8):
        assert addr == ADDR
        value = buf[0]
        if reg == CTRL3_C and value & SW_RESET:
            # SW_RESET clears the control registers (accelerometer in
            # power-down) and keeps the output registers.
            self.regs[CTRL1_XL] = 0x00
            self.regs[CTRL2_G] = 0x00
            self.regs[CTRL3_C] = IF_INC
            self._started_ms = None
            return
        if reg == CTRL1_XL:
            was_on = self.regs[CTRL1_XL] >> 4 != 0
            if value >> 4 == 0:
                self._started_ms = None
            elif not was_on:
                self._started_ms = self.now_ms
        self.regs[reg] = value


@pytest.fixture
def drv():
    module, _ = load_driver_mock("ism330dl", None)
    yield module
    cleanup_driver("ism330dl")


def make(drv, monkeypatch, chip):
    monkeypatch.setattr(drv, "sleep_ms", chip.sleep_ms)
    return drv.ISM330DL(chip)


def test_mock_first_read_after_init_ignores_a_stale_8g_sample(drv, monkeypatch):
    chip = FakeISM330DL(ctrl1_xl=CTRL1_XL_8G_104HZ)
    imu = make(drv, monkeypatch, chip)
    ax, ay, az = imu.acceleration_g()
    assert math.sqrt(ax * ax + ay * ay + az * az) == pytest.approx(1.0, abs=0.01)


def test_mock_init_waits_two_periods_after_turning_the_accelerometer_on(drv, monkeypatch):
    chip = FakeISM330DL()
    make(drv, monkeypatch, chip)
    assert chip.regs[CTRL1_XL] == 0x40  # 104 Hz, +-2 g
    assert chip.now_ms - chip._started_ms >= 20


# ----- Gyroscope turn-on time (ST AN5125, table 17: 70 ms + 3 samples) -----

GYRO_TURN_ON_MS = 99  # 70 ms + 3 samples at 104 Hz
GYRO_104HZ_250DPS = 0x40
GYRO_ODR_POWER_DOWN = 0x00
GYRO_ODR_12_5HZ = 0x01
GYRO_ODR_104HZ = 0x04
GYRO_ODR_208HZ = 0x05
GYRO_ODR_833HZ = 0x07
GYRO_FS_250DPS = 250
GYRO_FS_500DPS = 500


def test_mock_init_waits_the_gyroscope_turn_on_time(drv, monkeypatch):
    chip = FakeISM330DL()
    chip.gyro_started_ms = None
    original = chip.writeto_mem

    def spy(addr, reg, buf, *, addrsize=8):
        if reg == CTRL2_G and buf[0] >> 4 and chip.gyro_started_ms is None:
            chip.gyro_started_ms = chip.now_ms
        original(addr, reg, buf, addrsize=addrsize)

    chip.writeto_mem = spy
    make(drv, monkeypatch, chip)
    assert chip.regs[CTRL2_G] == GYRO_104HZ_250DPS
    assert chip.now_ms - chip.gyro_started_ms >= GYRO_TURN_ON_MS


def _imu(drv, monkeypatch):
    chip = FakeISM330DL()
    imu = make(drv, monkeypatch, chip)
    return chip, imu


def test_mock_power_on_after_power_off_waits_the_gyroscope_turn_on_time(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    imu.power_off()
    before = chip.now_ms
    imu.power_on()
    assert chip.now_ms - before >= GYRO_TURN_ON_MS


def test_mock_configure_gyro_from_power_down_waits_the_turn_on_time(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    imu.configure_gyro(GYRO_ODR_POWER_DOWN, GYRO_FS_250DPS)
    before = chip.now_ms
    imu.configure_gyro(GYRO_ODR_104HZ, GYRO_FS_250DPS)
    assert chip.now_ms - before >= GYRO_TURN_ON_MS


def test_mock_configure_gyro_to_power_down_does_not_wait(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    before = chip.now_ms
    imu.configure_gyro(GYRO_ODR_POWER_DOWN, GYRO_FS_250DPS)
    assert chip.now_ms == before


def test_mock_changing_the_gyro_scale_while_running_does_not_wait(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    before = chip.now_ms
    imu.configure_gyro(GYRO_ODR_104HZ, GYRO_FS_500DPS)
    imu.configure_gyro(GYRO_ODR_208HZ, GYRO_FS_500DPS)
    assert chip.now_ms == before


def test_mock_a_read_after_power_off_waits_once_for_the_gyroscope(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    chip.regs[STATUS_REG] = 0x07  # accel, gyro and temperature data ready
    imu.power_off()
    before = chip.now_ms
    imu.gyroscope_raw()
    assert chip.now_ms - before >= GYRO_TURN_ON_MS


def test_mock_turn_on_wait_depends_on_the_gyroscope_odr(drv, monkeypatch):
    chip, imu = _imu(drv, monkeypatch)
    waits = {}
    for odr in (GYRO_ODR_12_5HZ, GYRO_ODR_104HZ, GYRO_ODR_833HZ):
        imu.configure_gyro(GYRO_ODR_POWER_DOWN, GYRO_FS_250DPS)
        before = chip.now_ms
        imu.configure_gyro(odr, GYRO_FS_250DPS)
        waits[odr] = chip.now_ms - before
    assert waits == {GYRO_ODR_12_5HZ: 230, GYRO_ODR_104HZ: 99, GYRO_ODR_833HZ: 74}
