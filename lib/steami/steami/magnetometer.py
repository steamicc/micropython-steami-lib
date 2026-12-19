import math
from time import sleep_ms

from steami.board import Steami
from steami.const import (
    MAG_CAL_MAX_SAMPLES,
    MAG_CAL_SAMPLE_DELAY_MS,
    MAG_CAL_SAMPLES_PER_SECOND,
    Chip,
    Function,
    Vector,
)
from steami.handle import NAN, Handle

_ABSENT = Vector(NAN, NAN, NAN)
_UT_PER_LSB = 0.15  # 1.5 mG/LSB


def calibrate_minmax(driver: "LIS2MDL", seconds: float) -> bool:
    """Min/max calibration of a LIS2MDL driver over `seconds`, kept in the driver.

    Nothing is written to the config zone. True when every axis was turned
    enough (SteamiConfig.unturned_magnetometer_axis()), False otherwise. Does
    nothing and gives False for 0 seconds: with no sample the min/max would
    wipe the offsets and scales. A failed read raises OSError, with the
    calibration unchanged.
    """
    from steami_config import SteamiConfig

    if seconds <= 0:
        return False
    samples = min(int(seconds * MAG_CAL_SAMPLES_PER_SECOND), MAG_CAL_MAX_SAMPLES)
    driver.calibrate_minmax_3d(samples, MAG_CAL_SAMPLE_DELAY_MS)
    scales = (driver.x_scale, driver.y_scale, driver.z_scale)
    return SteamiConfig.unturned_magnetometer_axis(*scales) is None


def save_calibration(driver: "LIS2MDL") -> bool:
    """Write the calibration of a LIS2MDL driver to the config zone. True once written.

    Steami.calibrate() applies it again after a reset. Nothing is written
    when an axis was not turned enough (SteamiConfig.unturned_magnetometer_axis()),
    without a config zone, or when the zone does not hold valid JSON. The
    zone is read again first, so that its other settings are kept: a zone
    that the board read with settings and now reads empty is not written.
    save() erases the zone, then writes it: a write that fails after the
    erase is tried again, twice.
    """
    from steami_config import SteamiConfig, SteamiConfigSaveError

    scales = (driver.x_scale, driver.y_scale, driver.z_scale)
    if SteamiConfig.unturned_magnetometer_axis(*scales) is not None:
        return False
    config = Steami.config()
    if config is None:
        return False
    had_settings = not config.is_empty()
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
        config.load_strict()  # ValueError on a zone that is not JSON: nothing written
        if not config.is_empty():
            break
    else:
        if had_settings:
            return False  # a failed read, not an empty zone
    config.set_magnetometer_calibration(
        hard_iron_x=driver.x_off,
        hard_iron_y=driver.y_off,
        hard_iron_z=driver.z_off,
        soft_iron_x=driver.x_scale,
        soft_iron_y=driver.y_scale,
        soft_iron_z=driver.z_scale,
    )
    for attempt in range(3):
        if attempt:
            sleep_ms(200)
        try:
            config.save()
            break
        except SteamiConfigSaveError as err:
            if not err.zone_may_be_empty:
                return False  # the zone was not changed
    else:
        return False
    Steami._set_calibrated(Chip.LIS2MDL)
    return True


def calibrate_and_save(driver: "LIS2MDL", seconds: float) -> bool:
    """calibrate_minmax(), then save_calibration(); nothing is saved when it failed."""
    if not calibrate_minmax(driver, seconds):
        return False
    return save_calibration(driver)


def _field_ut(driver):
    # The offset is in LSB, as the drivers and the config zone keep it.
    x, y, z = driver.magnetic_field()
    return Vector(
        (x - driver.x_off) * _UT_PER_LSB,
        (y - driver.y_off) * _UT_PER_LSB,
        (z - driver.z_off) * _UT_PER_LSB,
    )


class Magnetometer(Handle):
    """Magnetic field in microtesla: LIS2MDL, on every release.

    Shares the chip with Compass. Creating it touches no hardware.
    """

    _NOUN = "magnetometer"
    _FALLBACK = "read() will return NAN."

    def __init__(self) -> None:
        super().__init__(Function.MAGNETOMETER)

    def read(self) -> "Vector":
        """Vector(x, y, z) in uT, offset removed; all nan when unavailable.

        Calls begin() on first use.
        """
        return self._read(_ABSENT, _field_ut)

    def x(self) -> float:
        return self.read().x

    def y(self) -> float:
        return self.read().y

    def z(self) -> float:
        return self.read().z

    def strength(self) -> float:
        """Norm of read() in uT; nan when unavailable."""
        x, y, z = self.read()
        return math.sqrt(x * x + y * y + z * z)

    def calibrate(self, seconds: float = 12, save: bool = False) -> bool:
        """Min/max calibration: turn the board in every direction meanwhile.

        Blocks for `seconds`. The result stays in the driver until the next
        reset. With save=True, it is also written to the config zone of the
        DAPLink chip (this changes the board), where Steami.calibrate()
        applies it again after a reset; see save_calibration(). Returns True
        when every axis was turned enough (and, with save=True, once the
        calibration is written), False otherwise: an axis not turned enough,
        a failed read, a failed write. Does nothing and returns False when
        unavailable or for 0.
        """
        return self._read(False, calibrate_and_save if save else calibrate_minmax, seconds)
