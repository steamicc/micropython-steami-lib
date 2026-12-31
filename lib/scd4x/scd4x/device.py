from time import sleep_ms, ticks_diff, ticks_ms

from scd4x.const import (
    ASC_PERIOD_STEP_H,
    CMD_AMBIENT_PRESSURE,
    CMD_FACTORY_RESET,
    CMD_FORCED_CALIBRATION,
    CMD_GET_ALTITUDE,
    CMD_GET_ASC_ENABLED,
    CMD_GET_ASC_INITIAL_PERIOD,
    CMD_GET_ASC_STANDARD_PERIOD,
    CMD_GET_ASC_TARGET,
    CMD_GET_DATA_READY,
    CMD_GET_SERIAL_NUMBER,
    CMD_GET_TEMPERATURE_OFFSET,
    CMD_GET_VARIANT,
    CMD_MEASURE_SINGLE_SHOT,
    CMD_PERSIST_SETTINGS,
    CMD_POWER_DOWN,
    CMD_READ_MEASUREMENT,
    CMD_REINIT,
    CMD_SELF_TEST,
    CMD_SET_ALTITUDE,
    CMD_SET_ASC_ENABLED,
    CMD_SET_ASC_INITIAL_PERIOD,
    CMD_SET_ASC_STANDARD_PERIOD,
    CMD_SET_ASC_TARGET,
    CMD_SET_TEMPERATURE_OFFSET,
    CMD_START_LOW_POWER_PERIODIC,
    CMD_START_PERIODIC,
    CMD_STOP_PERIODIC,
    CMD_WAKE_UP,
    CRC8_INIT,
    CRC8_POLYNOMIAL,
    DATA_READY_MASK,
    DELAY_DEFAULT_MS,
    DELAY_FACTORY_RESET_MS,
    DELAY_FORCED_CALIBRATION_MS,
    DELAY_PERSIST_MS,
    DELAY_REINIT_MS,
    DELAY_SELF_TEST_MS,
    DELAY_SINGLE_SHOT_MS,
    DELAY_STOP_MS,
    DELAY_WAKE_UP_MS,
    FORCED_CALIBRATION_FAILED,
    FORCED_CALIBRATION_ZERO,
    MAX_ALTITUDE_M,
    MAX_PRESSURE_HPA,
    MAX_REFERENCE_PPM,
    MAX_SELF_HEATING_OFFSET_C,
    MIN_PRESSURE_HPA,
    MIN_REFERENCE_PPM,
    PERIOD_5_S,
    PERIOD_30_S,
    POLL_MS,
    SCD4X_I2C_ADDR,
    SINGLE_SHOT_MARGIN_MS,
    VARIANT_SCD41,
    VARIANT_SCD43,
    VARIANT_SHIFT,
)
from scd4x.exceptions import (
    SCD4XCalibrationError,
    SCD4XCommunicationError,
    SCD4XCRCError,
    SCD4XNotFound,
    SCD4XNotSupported,
    SCD4XStateError,
    SCD4XTimeout,
)


class SCD4X(object):
    """MicroPython driver for the Sensirion SCD40, SCD41 and SCD43 CO2 sensors.

    The sensor has commands of 16 bits, not registers. While it measures
    periodically it accepts only a few of them: call stop_continuous() before
    changing a setting (SCD4XStateError otherwise).
    """

    def __init__(self, i2c: "I2C", address: int = SCD4X_I2C_ADDR) -> None:
        self.i2c = i2c
        self.address = address
        self._temp_gain = 1.0
        self._temp_offset = 0.0
        self._awake = True
        self._period = 0  # seconds, 0 when not in a periodic mode
        self._one_shot_start = None  # ticks of a single shot not read yet
        self._sample = None  # last raw words (CO2, temperature, humidity)
        self._sample_ticks = 0
        self._connect()

    # --------------------------------------------------
    # Low level I2C
    # --------------------------------------------------

    @staticmethod
    def _crc8(high, low):
        """Checksum of a word (datasheet p. 23)."""
        crc = CRC8_INIT
        for byte in (high, low):
            crc ^= byte
            for _ in range(8):
                crc = ((crc << 1) ^ CRC8_POLYNOMIAL if crc & 0x80 else crc << 1) & 0xFF
        return crc

    @staticmethod
    def _wait(delay_ms):
        """Wait at least delay_ms: sleep_ms() counts ticks and may end up to 1 ms early."""
        sleep_ms(delay_ms + 1)

    def _write_command(self, command, value=None, delay_ms=DELAY_DEFAULT_MS):
        """Send a command, with a word if there is one, and wait its execution time."""
        frame = bytes((command >> 8, command & 0xFF))
        if value is not None:
            high, low = value >> 8, value & 0xFF
            frame += bytes((high, low, self._crc8(high, low)))
        try:
            self.i2c.writeto(self.address, frame)
        except OSError as exc:
            raise SCD4XCommunicationError(
                "SCD4x refused command 0x{:04X}".format(command)
            ) from exc
        self._wait(delay_ms)

    def _read_words(self, command, count, value=None, delay_ms=DELAY_DEFAULT_MS):
        """Send a command, wait its execution time and return the words of the answer."""
        self._write_command(command, value, delay_ms)
        try:
            data = self.i2c.readfrom(self.address, 3 * count)
        except OSError as exc:
            raise SCD4XCommunicationError(
                "SCD4x gave no answer to command 0x{:04X}".format(command)
            ) from exc
        words = []
        for i in range(0, 3 * count, 3):
            if self._crc8(data[i], data[i + 1]) != data[i + 2]:
                raise SCD4XCRCError("Wrong checksum after command 0x{:04X}".format(command))
            words.append((data[i] << 8) | data[i + 1])
        return words

    def _read_word(self, command):
        return self._read_words(command, 1)[0]

    # --------------------------------------------------
    # State of the sensor
    # --------------------------------------------------

    def _connect(self):
        """Bring the sensor to idle, whatever a previous program left, and identify it."""
        try:
            # A reset of the board does not stop a sensor that measures, and
            # this is the only command that takes it back to idle.
            self._write_command(CMD_STOP_PERIODIC, delay_ms=DELAY_STOP_MS)
        except SCD4XCommunicationError:
            self._wake_up()  # asleep, or not there
        try:
            words = self._read_words(CMD_GET_SERIAL_NUMBER, 3)
        except SCD4XCommunicationError as exc:
            raise SCD4XNotFound("No SCD4x at address 0x{:02X}".format(self.address)) from exc
        self._serial = (words[0] << 32) | (words[1] << 16) | words[2]
        self._variant = self._read_word(CMD_GET_VARIANT) >> VARIANT_SHIFT

    def _wake_up(self):
        try:
            self._write_command(CMD_WAKE_UP, delay_ms=0)
        except SCD4XCommunicationError:
            pass  # the sensor never acknowledges this command (datasheet p. 20)
        self._wait(DELAY_WAKE_UP_MS)

    def _one_shot_remaining_ms(self):
        """Time left before the end of the single shot under way, 0 without one."""
        if self._one_shot_start is None:
            return 0
        left = DELAY_SINGLE_SHOT_MS - ticks_diff(ticks_ms(), self._one_shot_start)
        # Above the full time, the counter has wrapped: it ended long ago.
        return left if 0 < left <= DELAY_SINGLE_SHOT_MS else 0

    def _require_awake(self):
        """Raise if the sensor sleeps; wait for the end of a single shot."""
        if not self._awake:
            raise SCD4XStateError("SCD4x is asleep: call power_on() first")
        left = self._one_shot_remaining_ms()
        if left:
            self._wait(left)

    def _require_idle(self):
        """Raise if the sensor cannot take a command reserved to the idle state."""
        self._require_awake()
        if self._period:
            raise SCD4XStateError("SCD4x is measuring: call stop_continuous() first")

    def _has_single_shot(self):
        return self._variant in (VARIANT_SCD41, VARIANT_SCD43)

    # --------------------------------------------------
    # Identification
    # --------------------------------------------------

    def device_id(self) -> int:
        """Return the variant: VARIANT_SCD40 (0), VARIANT_SCD41 (1) or VARIANT_SCD43 (5).

        It is read once, by the constructor.
        """
        return self._variant

    def serial_number(self) -> int:
        """Return the serial number (48 bits), read once by the constructor."""
        return self._serial

    def self_test(self) -> bool:
        """Run the self test and return True if it finds no malfunction. It takes 10 s."""
        self._require_idle()
        return self._read_words(CMD_SELF_TEST, 1, delay_ms=DELAY_SELF_TEST_MS)[0] == 0

    # --------------------------------------------------
    # Power and mode control
    # --------------------------------------------------

    def set_continuous(self, period: "Scd4xPeriod" = PERIOD_5_S) -> None:
        """Start periodic measurements. The first one is ready after one period.

        Args:
            period: PERIOD_5_S, or PERIOD_30_S to save energy.
        """
        if period not in (PERIOD_5_S, PERIOD_30_S):
            raise ValueError("period must be PERIOD_5_S or PERIOD_30_S")
        self.stop_continuous()
        self._require_idle()
        self._write_command(
            CMD_START_PERIODIC if period == PERIOD_5_S else CMD_START_LOW_POWER_PERIODIC
        )
        self._period = period
        self._sample = None
        self._one_shot_start = None

    def stop_continuous(self) -> None:
        """Stop the periodic measurements and wait 500 ms. Does nothing if there are none."""
        if self._period:
            self._write_command(CMD_STOP_PERIODIC, delay_ms=DELAY_STOP_MS)
            self._period = 0

    def power_off(self) -> None:
        """Stop the measurements, then put the sensor to sleep.

        An SCD40 has no sleep command: it stays idle. The automatic
        self-calibration does not work with single shots separated by a sleep.
        """
        if not self._awake:
            return
        self.stop_continuous()
        self._require_idle()
        self._one_shot_start = None
        if self._has_single_shot():
            self._write_command(CMD_POWER_DOWN)
            self._awake = False

    def power_on(self) -> None:
        """Wake the sensor up, idle. Does nothing if it is awake."""
        if self._awake:
            return
        self._wake_up()
        self._read_words(CMD_GET_SERIAL_NUMBER, 3)  # the check of the datasheet (p. 20)
        self._awake = True

    def reboot(self) -> None:
        """Reload the settings saved in the sensor; the others are lost."""
        self._require_idle()
        self._one_shot_start = None
        self._write_command(CMD_REINIT, delay_ms=DELAY_REINIT_MS)

    # --------------------------------------------------
    # Measurements
    # --------------------------------------------------

    def data_ready(self) -> bool:
        """Return True when a new measurement waits in the sensor."""
        if self._one_shot_remaining_ms():
            return False  # no command is allowed during a single shot
        self._require_awake()
        return self._read_word(CMD_GET_DATA_READY) & DATA_READY_MASK != 0

    def _fetch(self):
        """Read the measurement of the sensor, which empties its buffer."""
        self._sample = self._read_words(CMD_READ_MEASUREMENT, 3)
        self._sample_ticks = ticks_ms()

    def _wait_and_fetch(self, timeout_ms):
        start = ticks_ms()
        while not self.data_ready():
            if ticks_diff(ticks_ms(), start) >= timeout_ms:
                raise SCD4XTimeout("No SCD4x measurement within {} ms".format(timeout_ms))
            sleep_ms(POLL_MS)
        self._fetch()

    def _is_stale(self):
        """True without a sample, or when the next one is due."""
        if self._sample is None:
            return True
        return ticks_diff(ticks_ms(), self._sample_ticks) > self._period * 1000

    def _values(self):
        """Convert the last raw words (datasheet p. 9)."""
        co2, temperature, humidity = self._sample
        celsius = -45.0 + 175.0 * temperature / 65535.0
        return co2, self._temp_gain * celsius + self._temp_offset, 100.0 * humidity / 65535.0

    def read(self) -> tuple[int, float, float]:
        """Return (co2_ppm, temperature_c, humidity_rh).

        In a periodic mode, return the last measurement: it changes once per
        period. The first call waits for the first one. Otherwise, take a
        single shot (5 s), which an SCD40 cannot do. To repeat measurements,
        use set_continuous(): single shots in a row disturb the automatic
        self-calibration and wear its memory (see set_auto_calibration_periods()).

        Raises:
            SCD4XTimeout: the next measurement is late, and did not come in two
                more periods of waiting, or a single shot gave nothing.
            SCD4XNotSupported: SCD40 without set_continuous().
        """
        if self._one_shot_start is not None:
            self._require_awake()
            # Forgotten even if the read fails: it empties the buffer (datasheet
            # p. 9), so the next read() must take a new single shot.
            self._one_shot_start = None
            self._wait_and_fetch(SINGLE_SHOT_MARGIN_MS)
        elif not self._period:
            return self.read_one_shot()
        elif self.data_ready():
            self._fetch()
        elif self._is_stale():
            self._wait_and_fetch(2000 * self._period)
        return self._values()

    def co2_ppm(self) -> int:
        """Return the CO2 concentration in ppm. See read()."""
        return self.read()[0]

    def temperature(self) -> float:
        """Return the temperature in °C. See read()."""
        return self.read()[1]

    def humidity(self) -> float:
        """Return the relative humidity in %RH. See read()."""
        return self.read()[2]

    def trigger_one_shot(self) -> None:
        """Start a single shot (SCD41, SCD43) without waiting: it takes 5 s.

        data_ready() tells when read() can return it at once.
        """
        if not self._has_single_shot():
            raise SCD4XNotSupported("SCD40 has no single shot: call set_continuous()")
        self._require_idle()
        self._write_command(CMD_MEASURE_SINGLE_SHOT, delay_ms=0)
        self._one_shot_start = ticks_ms()

    def read_one_shot(self) -> tuple[int, float, float]:
        """Take a single shot (SCD41, SCD43), wait 5 s, return (co2_ppm, temperature_c, humidity_rh)."""
        self.trigger_one_shot()
        return self.read()

    # --------------------------------------------------
    # Temperature correction, in the driver
    # --------------------------------------------------

    def set_temp_offset(self, offset_c: float) -> None:
        """Add an offset in °C to the temperature (gain 1.0), as the other drivers do.

        The humidity does not change: set_self_heating_offset() corrects both.
        """
        self._temp_gain = 1.0
        self._temp_offset = float(offset_c)

    def calibrate_temperature(
        self, ref_low: float, measured_low: float, ref_high: float, measured_high: float
    ) -> None:
        """Two-point calibration of the temperature, which replaces set_temp_offset().

        The measured values must be taken without correction (gain 1.0,
        offset 0.0). The humidity does not change.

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
    # Compensation, in the sensor
    # --------------------------------------------------

    def set_self_heating_offset(self, offset_c: float) -> None:
        """Set how much the sensor heats itself, in °C (0 to 20, 4 by default).

        The sensor subtracts it from the temperature and corrects the
        humidity. The CO2 value does not depend on it.
        """
        if not 0 <= offset_c <= MAX_SELF_HEATING_OFFSET_C:
            raise ValueError("offset_c must be between 0 and {}".format(MAX_SELF_HEATING_OFFSET_C))
        self._require_idle()
        self._write_command(CMD_SET_TEMPERATURE_OFFSET, round(offset_c * 65535 / 175))

    def self_heating_offset(self) -> float:
        """Return the self-heating offset of the sensor in °C."""
        self._require_idle()
        return self._read_word(CMD_GET_TEMPERATURE_OFFSET) * 175.0 / 65535.0

    def set_altitude_m(self, altitude_m: float) -> None:
        """Set the altitude, in m (0 to 3000), to correct the CO2 value.

        A pressure given with set_ambient_pressure_hpa() takes its place.
        """
        if not 0 <= altitude_m <= MAX_ALTITUDE_M:
            raise ValueError("altitude_m must be between 0 and {}".format(MAX_ALTITUDE_M))
        self._require_idle()
        self._write_command(CMD_SET_ALTITUDE, round(altitude_m))

    def altitude_m(self) -> int:
        """Return the altitude set in the sensor, in m."""
        self._require_idle()
        return self._read_word(CMD_GET_ALTITUDE)

    def set_ambient_pressure_hpa(self, pressure_hpa: float) -> None:
        """Set the air pressure, in hPa (700 to 1200), to correct the CO2 value.

        It is allowed during periodic measurements. The sensor forgets it when
        it is switched off.
        """
        if not MIN_PRESSURE_HPA <= pressure_hpa <= MAX_PRESSURE_HPA:
            raise ValueError(
                "pressure_hpa must be between {} and {}".format(MIN_PRESSURE_HPA, MAX_PRESSURE_HPA)
            )
        self._require_awake()
        self._write_command(CMD_AMBIENT_PRESSURE, round(pressure_hpa))

    def ambient_pressure_hpa(self) -> int:
        """Return the air pressure set in the sensor, in hPa. It is not a measurement."""
        self._require_awake()
        return self._read_word(CMD_AMBIENT_PRESSURE)

    # --------------------------------------------------
    # CO2 calibration
    # --------------------------------------------------

    @staticmethod
    def _check_reference(reference_ppm):
        if not MIN_REFERENCE_PPM <= reference_ppm <= MAX_REFERENCE_PPM:
            raise ValueError(
                "reference_ppm must be between {} and {}".format(
                    MIN_REFERENCE_PPM, MAX_REFERENCE_PPM
                )
            )
        return round(reference_ppm)

    def force_calibration(self, reference_ppm: float) -> int:
        """Calibrate the CO2 value on a known concentration; return the correction in ppm.

        First measure for 3 minutes or more in a stable and known air, in the
        mode used later, then call stop_continuous(). The sensor keeps the
        calibration when it is switched off.

        Args:
            reference_ppm: CO2 concentration around the sensor (400 to 5000).

        Raises:
            SCD4XCalibrationError: the sensor had not measured before.
        """
        reference_ppm = self._check_reference(reference_ppm)
        self._require_idle()
        word = self._read_words(
            CMD_FORCED_CALIBRATION, 1, reference_ppm, DELAY_FORCED_CALIBRATION_MS
        )[0]
        if word == FORCED_CALIBRATION_FAILED:
            raise SCD4XCalibrationError("Forced calibration failed: measure for 3 minutes first")
        return word - FORCED_CALIBRATION_ZERO

    def set_auto_calibration(self, enabled: bool) -> None:
        """Turn the automatic self-calibration on (as delivered) or off."""
        self._require_idle()
        self._write_command(CMD_SET_ASC_ENABLED, 1 if enabled else 0)

    def auto_calibration(self) -> bool:
        """Return True if the automatic self-calibration is on."""
        self._require_idle()
        return self._read_word(CMD_GET_ASC_ENABLED) == 1

    def set_auto_calibration_target_ppm(self, reference_ppm: float) -> None:
        """Set the lowest CO2 concentration the sensor meets regularly (400 by default)."""
        reference_ppm = self._check_reference(reference_ppm)
        self._require_idle()
        self._write_command(CMD_SET_ASC_TARGET, reference_ppm)

    def auto_calibration_target_ppm(self) -> int:
        """Return the target of the automatic self-calibration in ppm."""
        self._require_idle()
        return self._read_word(CMD_GET_ASC_TARGET)

    def set_auto_calibration_periods(self, initial_h: int, standard_h: int) -> None:
        """Set the periods of the automatic self-calibration (SCD41, SCD43).

        The sensor counts each single shot as 5 minutes. With another interval,
        give: wanted hours * 5 / interval in minutes. Below 5 minutes, the memory
        of the self-calibration also wears faster (datasheet p. 19, 21 and 22).

        Args:
            initial_h: hours before the first correction (44 by default).
            standard_h: hours between the next ones (156 by default). Both are
                multiples of 4; 0 corrects at once.
        """
        for hours in (initial_h, standard_h):
            if not 0 <= hours <= 0xFFFF or hours % ASC_PERIOD_STEP_H:
                raise ValueError("a period must be a multiple of {} h".format(ASC_PERIOD_STEP_H))
        self._require_periods()
        self._write_command(CMD_SET_ASC_INITIAL_PERIOD, initial_h)
        self._write_command(CMD_SET_ASC_STANDARD_PERIOD, standard_h)

    def auto_calibration_periods(self) -> tuple[int, int]:
        """Return (initial_h, standard_h) of the automatic self-calibration (SCD41, SCD43)."""
        self._require_periods()
        return (
            self._read_word(CMD_GET_ASC_INITIAL_PERIOD),
            self._read_word(CMD_GET_ASC_STANDARD_PERIOD),
        )

    def _require_periods(self):
        if not self._has_single_shot():
            raise SCD4XNotSupported("SCD40 has no settings of the calibration periods")
        self._require_idle()

    # --------------------------------------------------
    # Settings kept in the sensor
    # --------------------------------------------------

    def save_settings(self) -> None:
        """Save the settings in the sensor (EEPROM: 2000 writes at least, 800 ms).

        Self-heating offset, altitude and automatic self-calibration; not the
        air pressure.
        """
        self._require_idle()
        self._write_command(CMD_PERSIST_SETTINGS, delay_ms=DELAY_PERSIST_MS)

    def factory_reset(self) -> None:
        """Erase the saved settings and every CO2 calibration (1.2 s)."""
        self._require_idle()
        self._one_shot_start = None
        self._write_command(CMD_FACTORY_RESET, delay_ms=DELAY_FACTORY_RESET_MS)
