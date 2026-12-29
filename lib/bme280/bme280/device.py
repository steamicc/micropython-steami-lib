import struct
from time import sleep_ms, ticks_diff, ticks_ms

from micropython import const

from bme280.const import (
    BME280_CHIP_ID,
    BME280_I2C_DEFAULT_ADDR,
    FILTER_SHIFT,
    OSRS_P_SHIFT,
    OSRS_T_SHIFT,
    OSRS_X1,
    OSRS_X16,
    STANDBY_SHIFT,
)
from bme280.exceptions import BME280InvalidDevice, BME280NotFound

# Device identification
_REG_CHIP_ID = const(0xD0)

# Reset
_REG_SOFT_RESET = const(0xE0)
_SOFT_RESET_CMD = const(0xB6)

# Status
_REG_STATUS = const(0xF3)
_STATUS_MEASURING = const(0x08)
_STATUS_IM_UPDATE = const(0x01)

# Control registers
_REG_CTRL_HUM = const(0xF2)
_REG_CTRL_MEAS = const(0xF4)
_REG_CONFIG = const(0xF5)

# Data registers (burst read 0xF7-0xFE = 8 bytes)
_REG_DATA_START = const(0xF7)
_DATA_BLOCK_SIZE = const(8)
# Raw values of a channel which is not measured (OSRS_SKIP)
_SKIPPED_20BIT = const(0x80000)
_SKIPPED_16BIT = const(0x8000)

# Calibration data registers
_REG_CALIB_TEMP_PRESS = const(0x88)  # 26 bytes: T1..T3, P1..P9, _, H1
_CALIB_TP_SIZE = const(26)
_REG_CALIB_HUM = const(0xE1)  # 7 bytes: H2..H6
_CALIB_H_SIZE = const(7)

# Measurement modes
_MODE_SLEEP = const(0x00)
_MODE_FORCED = const(0x01)
_MODE_NORMAL = const(0x03)
_MODE_MASK = const(0x03)

# Timing
_RESET_DELAY_MS = const(10)


class BME280(object):
    """MicroPython driver for the Bosch BME280 temperature, humidity, and pressure sensor."""

    def __init__(self, i2c: "I2C", address: int = BME280_I2C_DEFAULT_ADDR) -> None:
        self.i2c = i2c
        self.address = address
        self.sea_level_pressure_hpa = 1013.25
        self._temp_gain = 1.0
        self._temp_offset = 0.0
        # ticks_ms() of the switch to normal mode, None once its first
        # measurement is over.
        self._continuous_since = None
        self._check_device()
        self._wait_boot()
        self._read_calibration()
        self._configure_default()

    # --------------------------------------------------
    # Low level I2C
    # --------------------------------------------------

    def _read_reg(self, reg):
        """Read a single byte from register."""
        return self.i2c.readfrom_mem(self.address, reg, 1)[0]

    def _read_block(self, reg, length):
        """Read a block of bytes from consecutive registers."""
        return self.i2c.readfrom_mem(self.address, reg, length)

    def _write_reg(self, reg, value):
        """Write a single byte to register."""
        self.i2c.writeto_mem(self.address, reg, bytes([value]))

    # --------------------------------------------------
    # Calibration data
    # --------------------------------------------------

    def _read_calibration(self):
        """Read factory calibration (trimming) parameters from NVM."""
        # Block 1: 0x88, 26 bytes — T1..T3, P1..P9, _, H1
        tp = self._read_block(_REG_CALIB_TEMP_PRESS, _CALIB_TP_SIZE)
        (
            self.dig_T1,
            self.dig_T2,
            self.dig_T3,
            self.dig_P1,
            self.dig_P2,
            self.dig_P3,
            self.dig_P4,
            self.dig_P5,
            self.dig_P6,
            self.dig_P7,
            self.dig_P8,
            self.dig_P9,
            _,
            self.dig_H1,
        ) = struct.unpack("<HhhHhhhhhhhhBB", tp)

        # Block 2: 0xE1, 7 bytes — H2..H6
        hum = self._read_block(_REG_CALIB_HUM, _CALIB_H_SIZE)
        self.dig_H2 = struct.unpack("<h", hum[0:2])[0]
        self.dig_H3 = hum[2]
        # H4 and H5 share register 0xE5 (12-bit values packed across 3 bytes)
        self.dig_H4 = (hum[3] << 4) | (hum[4] & 0x0F)
        if self.dig_H4 > 2047:
            self.dig_H4 -= 4096
        self.dig_H5 = (hum[4] >> 4) | (hum[5] << 4)
        if self.dig_H5 > 2047:
            self.dig_H5 -= 4096
        self.dig_H6 = struct.unpack("<b", bytes([hum[6]]))[0]

        # t_fine is computed during temperature compensation
        self.t_fine = 0

    # --------------------------------------------------
    # Device identification and initialization
    # --------------------------------------------------

    def _check_device(self):
        """Verify device presence and ID."""
        try:
            chip_id = self.device_id()
        except OSError as err:
            raise BME280NotFound(
                "BME280 not found at address 0x{:02X}".format(self.address)
            ) from err
        if chip_id != BME280_CHIP_ID:
            raise BME280InvalidDevice(
                "Expected chip ID 0x{:02X}, got 0x{:02X}".format(BME280_CHIP_ID, chip_id)
            )

    def _configure_default(self):
        """Apply default configuration.

        A restart of the board does not reset the sensor: it still has the mode,
        the filter and the standby time of the previous program.
        """
        # Sleep first: the sensor may ignore CONFIG in normal mode
        self._write_reg(_REG_CTRL_MEAS, _MODE_SLEEP)
        # Filter off, standby 0.5 ms
        self._write_reg(_REG_CONFIG, 0x00)
        # Set humidity oversampling (must be written before ctrl_meas)
        self._write_reg(_REG_CTRL_HUM, OSRS_X1)
        # Set temperature and pressure oversampling, sleep mode
        self._write_reg(
            _REG_CTRL_MEAS,
            (OSRS_X1 << OSRS_T_SHIFT) | (OSRS_X1 << OSRS_P_SHIFT) | _MODE_SLEEP,
        )

    def _wait_boot(self, timeout_ms=50):
        """Wait for NVM data copy to complete. Raises on timeout."""
        for _ in range(timeout_ms // 5):
            if not (self._read_reg(_REG_STATUS) & _STATUS_IM_UPDATE):
                return
            sleep_ms(5)
        raise OSError("BME280 NVM copy timeout")

    def device_id(self) -> int:
        """Read chip ID register. Expected: 0x60."""
        return self._read_reg(_REG_CHIP_ID)

    def soft_reset(self) -> None:
        """Reset the sensor, re-read calibration, and apply the default configuration."""
        self._write_reg(_REG_SOFT_RESET, _SOFT_RESET_CMD)
        sleep_ms(_RESET_DELAY_MS)
        self._wait_boot()
        self._read_calibration()
        self._configure_default()

    def reset(self) -> None:
        """Same as :meth:`soft_reset`."""
        self.soft_reset()

    # --------------------------------------------------
    # Power and mode control
    # --------------------------------------------------

    def power_off(self) -> None:
        """Enter sleep mode. Stops all measurements."""
        ctrl = self._read_reg(_REG_CTRL_MEAS)
        self._write_reg(_REG_CTRL_MEAS, ctrl & ~_MODE_MASK)

    def power_on(self) -> None:
        """Enter normal mode. Continuous measurements at configured standby rate."""
        self._write_normal(self._read_reg(_REG_CTRL_MEAS))

    def _write_normal(self, ctrl):
        """Write ctrl_meas with the normal mode: the first measurement starts."""
        self._write_reg(_REG_CTRL_MEAS, (ctrl & ~_MODE_MASK) | _MODE_NORMAL)
        self._continuous_since = ticks_ms()

    def set_continuous(self, standby: "Bme280Standby | None" = None) -> None:
        """Start continuous measurements in normal mode.

        The first reading that follows waits for the first measurement.

        Args:
            standby: standby time constant (STANDBY_0_5_MS .. STANDBY_1000_MS).
                     If None, the current config register value is kept.
        """
        if standby is not None:
            self.set_standby(standby)
        self.power_on()

    # --------------------------------------------------
    # Sensor configuration
    # --------------------------------------------------

    def set_oversampling(
        self,
        temperature: "Bme280Oversampling | None" = None,
        pressure: "Bme280Oversampling | None" = None,
        humidity: "Bme280Oversampling | None" = None,
    ) -> None:
        """Configure oversampling for one or more channels.

        Args:
            temperature: OSRS_SKIP .. OSRS_X16 (None = keep current).
            pressure: OSRS_SKIP .. OSRS_X16 (None = keep current).
            humidity: OSRS_SKIP .. OSRS_X16 (None = keep current).
        """
        if humidity is not None:
            self._write_reg(_REG_CTRL_HUM, humidity)
        ctrl = self._read_reg(_REG_CTRL_MEAS)
        if temperature is not None:
            ctrl = (ctrl & ~(0x07 << OSRS_T_SHIFT)) | (temperature << OSRS_T_SHIFT)
        if pressure is not None:
            ctrl = (ctrl & ~(0x07 << OSRS_P_SHIFT)) | (pressure << OSRS_P_SHIFT)
        # ctrl_meas must always be rewritten: changes to ctrl_hum are only
        # latched when ctrl_meas is written (datasheet section 5.4.3).
        self._write_reg(_REG_CTRL_MEAS, ctrl)

    def set_iir_filter(self, coefficient: "Bme280Filter") -> None:
        """Configure the IIR filter coefficient.

        Args:
            coefficient: FILTER_OFF .. FILTER_16.
        """
        self._write_config(FILTER_SHIFT, coefficient)

    def set_standby(self, standby: "Bme280Standby") -> None:
        """Configure the standby time for normal mode.

        Args:
            standby: STANDBY_0_5_MS .. STANDBY_1000_MS.
        """
        self._write_config(STANDBY_SHIFT, standby)

    def _write_config(self, shift, value):
        """Change one field of CONFIG, which the sensor may ignore in normal mode."""
        ctrl = self._read_reg(_REG_CTRL_MEAS)
        normal = (ctrl & _MODE_MASK) == _MODE_NORMAL
        if normal:
            self._write_reg(_REG_CTRL_MEAS, ctrl & ~_MODE_MASK)
        config = self._read_reg(_REG_CONFIG)
        self._write_reg(_REG_CONFIG, (config & ~(0x07 << shift)) | (value << shift))
        if normal:
            self._write_normal(ctrl)

    def measurement_time_ms(self) -> int:
        """Return the maximum measurement time in milliseconds (int, rounded up).

        Computed from the current oversampling settings using the formula
        from the BME280 datasheet (section 9.1). The result is always an
        integer ceiling so it can be passed directly to ``sleep_ms()``.
        """
        ctrl_meas = self._read_reg(_REG_CTRL_MEAS)
        osrs_t = (ctrl_meas >> OSRS_T_SHIFT) & 0x07
        osrs_p = (ctrl_meas >> OSRS_P_SHIFT) & 0x07
        osrs_h = self._read_reg(_REG_CTRL_HUM) & 0x07
        t_ms = 1.25
        # The codes above OSRS_X16 are x16 too
        if osrs_t:
            t_ms += 2.3 * (1 << (min(osrs_t, OSRS_X16) - 1))
        if osrs_p:
            t_ms += 2.3 * (1 << (min(osrs_p, OSRS_X16) - 1)) + 0.575
        if osrs_h:
            t_ms += 2.3 * (1 << (min(osrs_h, OSRS_X16) - 1)) + 0.575
        return int(t_ms) + (1 if t_ms != int(t_ms) else 0)

    # --------------------------------------------------
    # Status
    # --------------------------------------------------

    def _status(self):
        """Return the raw STATUS register value."""
        return self._read_reg(_REG_STATUS)

    def data_ready(self) -> bool:
        """Return True when all measurements are available."""
        return not (self._status() & _STATUS_MEASURING)

    def temperature_ready(self) -> bool:
        """Return True when temperature data is available."""
        return self.data_ready()

    def pressure_ready(self) -> bool:
        """Return True when pressure data is available."""
        return self.data_ready()

    def humidity_ready(self) -> bool:
        """Return True when humidity data is available."""
        return self.data_ready()

    # --------------------------------------------------
    # Forced measurement trigger
    # --------------------------------------------------

    def _is_sleep_mode(self):
        """Return True if the sensor is in sleep mode."""
        return (self._read_reg(_REG_CTRL_MEAS) & _MODE_MASK) == _MODE_SLEEP

    def _ensure_data(self):
        """Trigger a forced measurement if the sensor is in sleep mode.

        In sleep mode it triggers a single conversion and waits for
        completion so that subsequent register reads return fresh data. In
        normal mode it only waits for the end of the first measurement: the
        data registers hold no measurement before.
        """
        if self._is_sleep_mode():
            self.trigger_one_shot()
            self._wait_measurement()
        elif self._continuous_since is not None:
            elapsed = ticks_diff(ticks_ms(), self._continuous_since)
            duration = self.measurement_time_ms()
            # A negative elapsed is a switch more than six days old
            if 0 <= elapsed <= duration:
                sleep_ms(duration - elapsed + 1)
            self._continuous_since = None

    def trigger_one_shot(self) -> None:
        """Trigger a single forced measurement. Poll data_ready() for completion."""
        ctrl = self._read_reg(_REG_CTRL_MEAS)
        self._write_reg(_REG_CTRL_MEAS, (ctrl & ~_MODE_MASK) | _MODE_FORCED)

    def _wait_measurement(self):
        """Wait for measurement to complete. Raises on timeout.

        The timeout is derived from :meth:`measurement_time_ms` with a
        2x safety margin so that high-oversampling configurations (e.g.
        x16/x16/x16 ≈ 113 ms) never hit a spurious timeout.
        """
        timeout_ms = self.measurement_time_ms() * 2 + 10
        for _ in range(timeout_ms // 5):
            if self.data_ready():
                return
            sleep_ms(5)
        raise OSError("BME280 measurement timeout")

    # --------------------------------------------------
    # Raw data burst read
    # --------------------------------------------------

    def _read_raw(self):
        """Read raw ADC values via burst read (0xF7-0xFE, 8 bytes).

        Returns (raw_temp, raw_press, raw_hum) as 20-bit/20-bit/16-bit integers.
        """
        data = self._read_block(_REG_DATA_START, _DATA_BLOCK_SIZE)
        raw_press = (data[0] << 12) | (data[1] << 4) | (data[2] >> 4)
        raw_temp = (data[3] << 12) | (data[4] << 4) | (data[5] >> 4)
        raw_hum = (data[6] << 8) | data[7]
        return raw_temp, raw_press, raw_hum

    def _is_skipped(self, reg, shift):
        """Return True if the oversampling of a channel is OSRS_SKIP.

        Only read when the raw value is the one of a disabled channel, which
        a real measurement may also give.
        """
        return not (self._read_reg(reg) >> shift) & 0x07

    # --------------------------------------------------
    # Compensation formulas (BME280 datasheet section 4.2.3)
    # --------------------------------------------------

    def _compensate_temperature(self, raw_temp):
        """Compute compensated temperature in hundredths of °C. Updates t_fine."""
        var1 = (((raw_temp >> 3) - (self.dig_T1 << 1)) * self.dig_T2) >> 11
        var2 = (
            (((raw_temp >> 4) - self.dig_T1) * ((raw_temp >> 4) - self.dig_T1)) >> 12
        ) * self.dig_T3 >> 14
        self.t_fine = var1 + var2
        return (self.t_fine * 5 + 128) >> 8

    def _corrected_temperature(self, raw_temp):
        """Return the temperature in degrees C with gain/offset applied.

        ``t_fine`` (used by pressure and humidity) stays uncorrected. It is
        None when the temperature is disabled: no channel can be computed.
        """
        if raw_temp == _SKIPPED_20BIT and self._is_skipped(_REG_CTRL_MEAS, OSRS_T_SHIFT):
            self.t_fine = None
            return float("nan")
        factory = self._compensate_temperature(raw_temp) / 100.0
        return self._temp_gain * factory + self._temp_offset

    def _pressure(self, raw_press):
        """Return the pressure in hPa, from the t_fine of the same measurement."""
        if self.t_fine is None or (
            raw_press == _SKIPPED_20BIT and self._is_skipped(_REG_CTRL_MEAS, OSRS_P_SHIFT)
        ):
            return float("nan")
        return self._compensate_pressure(raw_press) / 25600.0

    def _humidity(self, raw_hum):
        """Return the humidity in %RH, from the t_fine of the same measurement."""
        if self.t_fine is None or (
            raw_hum == _SKIPPED_16BIT and self._is_skipped(_REG_CTRL_HUM, 0)
        ):
            return float("nan")
        return self._compensate_humidity(raw_hum) / 1024.0

    def _read_all(self):
        """Return (temp_c, press_hpa, hum_rh) from the data registers."""
        raw_temp, raw_press, raw_hum = self._read_raw()
        temp_c = self._corrected_temperature(raw_temp)
        return temp_c, self._pressure(raw_press), self._humidity(raw_hum)

    def _compensate_pressure(self, raw_press):
        """Compute compensated pressure in Pa (Q24.8 fixed point)."""
        var1 = self.t_fine - 128000
        var2 = var1 * var1 * self.dig_P6
        var2 = var2 + ((var1 * self.dig_P5) << 17)
        var2 = var2 + (self.dig_P4 << 35)
        var1 = ((var1 * var1 * self.dig_P3) >> 8) + ((var1 * self.dig_P2) << 12)
        var1 = ((1 << 47) + var1) * self.dig_P1 >> 33
        if var1 == 0:
            return 0
        p = 1048576 - raw_press
        p = (((p << 31) - var2) * 3125) // var1
        var1 = (self.dig_P9 * (p >> 13) * (p >> 13)) >> 25
        var2 = (self.dig_P8 * p) >> 19
        return ((p + var1 + var2) >> 8) + (self.dig_P7 << 4)

    def _compensate_humidity(self, raw_hum):
        """Compute compensated humidity in Q22.10 fixed point."""
        h = self.t_fine - 76800
        # The ">> 14" applies to the second factor only, as in the datasheet.
        h = ((((raw_hum << 14) - (self.dig_H4 << 20) - (self.dig_H5 * h)) + 16384) >> 15) * (
            (
                (
                    ((((h * self.dig_H6) >> 10) * (((h * self.dig_H3) >> 11) + 32768)) >> 10)
                    + 2097152
                )
                * self.dig_H2
                + 8192
            )
            >> 14
        )
        h = h - (((((h >> 15) * (h >> 15)) >> 7) * self.dig_H1) >> 4)
        h = max(h, 0)
        h = min(h, 419430400)
        return h >> 12

    # --------------------------------------------------
    # Temperature calibration
    # --------------------------------------------------

    def set_temp_offset(self, offset_c: float) -> None:
        """Set a temperature offset in °C (gain remains 1.0).

        It replaces any two-point calibration: the gain goes back to 1.0.

        Args:
            offset_c: offset value in degrees Celsius.
        """
        self._temp_gain = 1.0
        self._temp_offset = float(offset_c)

    def calibrate_temperature(
        self, ref_low: float, measured_low: float, ref_high: float, measured_high: float
    ) -> None:
        """Two-point calibration from reference measurements.

        Computes gain and offset so that the sensor reading is adjusted
        to match reference values at two temperature points. The measured
        values must be taken without calibration (gain 1.0, offset 0.0).
        Pressure and humidity are not affected.

        Args:
            ref_low: reference temperature at the low point (°C).
            measured_low: sensor reading at the low point (°C).
            ref_high: reference temperature at the high point (°C).
            measured_high: sensor reading at the high point (°C).
        """
        delta = float(measured_high - measured_low)
        if delta == 0.0:
            raise ValueError("measured_low and measured_high must differ")
        self._temp_gain = float(ref_high - ref_low) / delta
        self._temp_offset = float(ref_low) - self._temp_gain * float(measured_low)

    # --------------------------------------------------
    # Public measurement methods
    # --------------------------------------------------

    def temperature(self) -> float:
        """Return compensated temperature in °C (float).

        If the sensor is in sleep mode, a forced measurement is triggered
        automatically before reading.
        """
        self._ensure_data()
        raw_temp, _, _ = self._read_raw()
        return self._corrected_temperature(raw_temp)

    def pressure_hpa(self) -> float:
        """Return compensated pressure in hPa (float).

        If the sensor is in sleep mode, a forced measurement is triggered
        automatically before reading.
        """
        self._ensure_data()
        raw_temp, raw_press, _ = self._read_raw()
        self._corrected_temperature(raw_temp)
        return self._pressure(raw_press)

    def humidity(self) -> float:
        """Return compensated relative humidity in %RH (float).

        If the sensor is in sleep mode, a forced measurement is triggered
        automatically before reading.
        """
        self._ensure_data()
        raw_temp, _, raw_hum = self._read_raw()
        self._corrected_temperature(raw_temp)
        return self._humidity(raw_hum)

    def read(self) -> tuple[float, float, float]:
        """Return (temperature_c, pressure_hpa, humidity_rh) tuple.

        A channel disabled with ``OSRS_SKIP`` is ``nan``, here and in the
        methods of one channel. Without the temperature, the three are.

        If the sensor is in sleep mode, a forced measurement is triggered
        automatically before reading.
        """
        self._ensure_data()
        return self._read_all()

    def read_one_shot(self) -> tuple[float, float, float]:
        """Trigger a forced measurement, wait, and return (temp_c, press_hpa, hum_rh).

        Reads registers directly without calling _ensure_data() to avoid
        a double trigger (forced mode returns the sensor to sleep).
        """
        self.trigger_one_shot()
        self._wait_measurement()
        return self._read_all()

    def altitude(
        self, sea_level_hpa: float | None = None, pressure_hpa: float | None = None
    ) -> float:
        """Return estimated altitude in meters (ICAO barometric formula).

        The first parameter is the sea-level pressure, as in Arduino
        ``altitude(seaLevelHpa)`` and ``steami.Pressure.altitude()``.

        Args:
            sea_level_hpa: sea-level reference pressure in hPa. If None,
                           ``sea_level_pressure_hpa`` is used (1013.25 hPa
                           by default, adjustable).
            pressure_hpa: measured pressure in hPa. If None, a new reading
                          is taken via :meth:`pressure_hpa`.

        Raises:
            ValueError: if the sea-level pressure is not positive.
        """
        if sea_level_hpa is None:
            sea_level_hpa = self.sea_level_pressure_hpa
        if sea_level_hpa <= 0:
            raise ValueError("sea_level_hpa must be positive")
        p = self.pressure_hpa() if pressure_hpa is None else pressure_hpa
        return 44330.0 * (1.0 - (p / sea_level_hpa) ** 0.1903)

    def dew_point(self) -> float:
        """Return dew point temperature in degrees Celsius.

        Uses the Magnus formula (see :meth:`dew_point_from`) with the
        current temperature and relative humidity readings.  Both values
        come from a single ``read()`` call to ensure consistency.
        """
        t, _, rh = self.read()
        return BME280.dew_point_from(t, rh)

    @staticmethod
    def dew_point_from(temperature_c: float, humidity_pct: float) -> float:
        """Return the dew point in degrees Celsius from values already read.

        Magnus formula (Alduchov & Eskridge, 1996), as Arduino
        ``dewPointFrom(temperatureC, humidityPct)``. It takes no new
        measurement: pass the temperature and humidity from :meth:`read`
        so that the dew point matches them.

        Args:
            temperature_c: temperature in degrees Celsius.
            humidity_pct: relative humidity in %. Values below 0.01 % are
                          clamped to 0.01 %, since the logarithm needs a
                          strictly positive argument.

        Returns ``nan`` at -243.04 °C, the pole of the formula, and ``inf``
        when ``17.625 - gamma`` is zero, as the float divisions of Arduino
        do, instead of raising ``ZeroDivisionError``.
        """
        from math import log

        rh = max(humidity_pct, 0.01)
        sum_b_t = 243.04 + temperature_c
        if sum_b_t == 0:
            # Arduino: 17.625 * T / 0 is -inf, then -inf / inf is NaN
            return float("nan")
        gamma = log(rh / 100.0) + 17.625 * temperature_c / sum_b_t
        a_minus_gamma = 17.625 - gamma
        if a_minus_gamma == 0:
            # Arduino: 243.04 * 17.625 / 0 is +inf
            return float("inf")
        return 243.04 * gamma / a_minus_gamma
