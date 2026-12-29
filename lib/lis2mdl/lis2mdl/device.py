# device.py
# This driver is for the LIS2MDL magnetometer sensor. It provides methods for initialization, calibration, and reading magnetic field data.

import math
from time import sleep_ms

from micropython import const

from lis2mdl.const import (
    LIS2MDL_I2C_ADDR,
)

# Register addresses
_LIS2MDL_WHO_AM_I = const(0x4F)  # Device identification register
_LIS2MDL_WHO_AM_I_VALUE = const(0x40)
_LIS2MDL_CFG_REG_A = const(0x60)  # Configuration register A
_LIS2MDL_CFG_REG_B = const(0x61)  # Configuration register B
_LIS2MDL_CFG_REG_C = const(0x62)  # Configuration register C
_LIS2MDL_STATUS_REG = const(0x67)  # Status register

# Output data registers
_LIS2MDL_OUTX_L_REG = const(0x68)  # X-axis output low byte

# Offset registers
_LIS2MDL_OFFSET_X_REG_L = const(0x45)  # X-axis offset low byte
_LIS2MDL_OFFSET_Y_REG_L = const(0x47)  # Y-axis offset low byte
_LIS2MDL_OFFSET_Z_REG_L = const(0x49)  # Z-axis offset low byte

# Temperature output registers
_LIS2MDL_TEMP_OUT_L_REG = const(0x6E)  # Temperature output low byte
_LIS2MDL_TEMP_OUT_H_REG = const(0x6F)  # Temperature output high byte

# Temperature conversion
_LIS2MDL_TEMP_SENSITIVITY = const(8)  # LSB/°C
_LIS2MDL_TEMP_OFFSET = const(25)  # °C (not guaranteed by datasheet, empirical default)

# Interrupt control and source registers
_LIS2MDL_INT_SOURCE_REG = const(0x64)  # Interrupt source register


class LIS2MDL(object):
    # Default calibration offsets and scales for the magnetometer
    x_off = 0
    y_off = 0
    z_off = 0

    x_scale = 1
    y_scale = 1
    z_scale = 1

    def __init__(
        self,
        i2c: "I2C",
        address: int = LIS2MDL_I2C_ADDR,
        odr_hz: "Lis2mdlOdr" = 10,
        temp_comp: bool = True,
        low_power: bool = False,
        drdy_enable: bool = False,
    ) -> None:
        # Initialize the LIS2MDL sensor with the given I2C interface and settings.
        odr_bits = {10: 0b00, 20: 0b01, 50: 0b10, 100: 0b11}.get(odr_hz)
        if odr_bits is None:
            raise ValueError("hz must be 10, 20, 50 or 100")
        self.i2c = i2c
        self.address = address
        self.writebuffer = bytearray(1)
        self.readbuffer = bytearray(1)

        self._temp_gain = 1.0
        self._temp_offset = 0.0
        self._temp_base_offset = _LIS2MDL_TEMP_OFFSET

        if self.device_id() != _LIS2MDL_WHO_AM_I_VALUE:
            raise OSError("LIS2MDL not found: wrong chip ID, check wiring")

        self._end_measurement()

        # Perform a soft reset to ensure the sensor starts in a known state.
        self._write_reg(_LIS2MDL_CFG_REG_A, 0x20)  # SOFT_RST=1 (not 0x10)
        sleep_ms(10)  # Small delay for reset to complete

        # Configure the sensor's operating mode, output data rate, and other settings.
        comp = 1 if temp_comp else 0
        lp = 1 if low_power else 0
        cfg_a = (comp << 7) | (lp << 4) | (odr_bits << 2) | 0b00
        self._write_reg(_LIS2MDL_CFG_REG_A, cfg_a)  # Essential to exit IDLE mode

        # Configure low-pass filter and other optional settings.
        self._write_reg(_LIS2MDL_CFG_REG_B, 0x00)  # Default: LPF and offset cancellation off

        # Enable block data update and optionally configure the DRDY pin.
        cfg_c = 0x10 | (0x01 if drdy_enable else 0x00)
        self._write_reg(_LIS2MDL_CFG_REG_C, cfg_c)

    ##
    # --- SET functions ---
    ##

    # --- Modes / frequency (CFG_REG_A: 0x60) ---
    def set_mode(self, mode: "Lis2mdlMode") -> None:
        # MD1..MD0: 00=continuous, 01=single, 11=idle
        md = {"continuous": 0b00, "single": 0b01, "idle": 0b11}.get(mode)
        if md is None:
            raise ValueError("invalid mode")
        reg = self._read_reg(_LIS2MDL_CFG_REG_A)
        reg = (reg & ~0b11) | md
        self._write_reg(_LIS2MDL_CFG_REG_A, reg)

    def set_odr(self, hz: "Lis2mdlOdr") -> None:
        # ODR1..0: 00=10Hz, 01=20Hz, 10=50Hz, 11=100Hz
        odr_bits = {10: 0b00, 20: 0b01, 50: 0b10, 100: 0b11}.get(hz)
        if odr_bits is None:
            raise ValueError("hz must be 10, 20, 50 or 100")
        reg = self._read_reg(_LIS2MDL_CFG_REG_A)
        reg = (reg & ~(0b11 << 2)) | (odr_bits << 2)
        self._write_reg(_LIS2MDL_CFG_REG_A, reg)

    def set_continuous(self, hz: "Lis2mdlOdr" = 10) -> None:
        self.set_odr(hz)
        self.set_mode("continuous")

    def trigger_one_shot(self) -> None:
        # Read the last values, or data_ready() stays true for them.
        self._read_field()
        self.set_mode("single")

    def read_one_shot(self) -> tuple[int, int, int]:
        self.trigger_one_shot()
        for _ in range(50):
            if self.data_ready():
                # Not magnetic_field(): the sensor is idle again, it would
                # start another conversion.
                return self._read_field()
            sleep_ms(2)
        raise OSError("LIS2MDL one-shot data ready timeout")

    def set_low_power(self, enabled: bool) -> None:
        # LP bit (bit4) : 0=High-Res, 1=Low-Power
        reg = self._read_reg(_LIS2MDL_CFG_REG_A)
        if enabled:
            reg |= 1 << 4
        else:
            reg &= ~(1 << 4)
        self._write_reg(_LIS2MDL_CFG_REG_A, reg)

    # --- Filters / offset cancellation (CFG_REG_B: 0x61) ---
    def set_low_pass(self, enabled: bool) -> None:
        # LPF (bit0)
        reg = self._read_reg(_LIS2MDL_CFG_REG_B)
        if enabled:
            reg |= 1 << 0
        else:
            reg &= ~(1 << 0)
        self._write_reg(_LIS2MDL_CFG_REG_B, reg)

    def set_offset_cancellation(self, enabled: bool, oneshot: bool = False) -> None:
        # OFF_CANC (bit1), OFF_CANC_ONE_SHOT (bit4)
        reg = self._read_reg(_LIS2MDL_CFG_REG_B)
        if enabled:
            reg |= 1 << 1
        else:
            reg &= ~(1 << 1)
        if oneshot:
            reg |= 1 << 4
        else:
            reg &= ~(1 << 4)
        self._write_reg(_LIS2MDL_CFG_REG_B, reg)

    # --- Interface options / BDU (CFG_REG_C: 0x62) ---
    def set_bdu(self, enable: bool = True) -> None:
        # BDU (bit4)
        reg = self._read_reg(_LIS2MDL_CFG_REG_C)
        if enable:
            reg |= 1 << 4
        else:
            reg &= ~(1 << 4)
        self._write_reg(_LIS2MDL_CFG_REG_C, reg)

    def set_endianness(self, big_endian: bool) -> None:
        # BLE (bit3)
        reg = self._read_reg(_LIS2MDL_CFG_REG_C)
        if big_endian:
            reg |= 1 << 3
        else:
            reg &= ~(1 << 3)
        self._write_reg(_LIS2MDL_CFG_REG_C, reg)

    def use_spi_4wire(self, enable: bool) -> None:
        # 4WSPI (bit2)
        reg = self._read_reg(_LIS2MDL_CFG_REG_C)
        if enable:
            reg |= 1 << 2
        else:
            reg &= ~(1 << 2)
        self._write_reg(_LIS2MDL_CFG_REG_C, reg)

    # --- Compass: heading offset & declination (software) ---
    _heading_offset_deg = 0.0  # user setting: align your physical 0°
    _declination_deg = 0.0  # true north vs magnetic north

    def set_heading_offset(self, deg: float) -> None:
        self._heading_offset_deg = float(deg)

    def set_declination(self, deg: float) -> None:
        self._declination_deg = float(deg)

    # (heading_flat_only uses atan2(-x, y) on the calibrated X/Y, then adds offsets)

    def _write_reg(self, reg, data):
        # Write a byte to a specific register.
        self.writebuffer[0] = data
        self.i2c.writeto_mem(self.address, reg, self.writebuffer)

    def _write_16(self, reg_l, value):
        value &= 0xFFFF
        self._write_reg(reg_l, value & 0xFF)
        self._write_reg(reg_l + 1, (value >> 8) & 0xFF)

    def set_hw_offsets(self, x: int, y: int, z: int) -> None:
        # writes to OFFSET_X/Y/Z_REG_L/H
        self._write_16(_LIS2MDL_OFFSET_X_REG_L, x)
        self._write_16(_LIS2MDL_OFFSET_Y_REG_L, y)
        self._write_16(_LIS2MDL_OFFSET_Z_REG_L, z)

    ##
    # --- READ functions ---
    ##

    def _end_measurement(self):
        """Go idle and leave a running measurement the time to end.

        A soft reset during a measurement makes the next temperature wrong,
        up to 280 °C on a board.
        """
        if not self.is_idle():
            self.set_mode("idle")
            sleep_ms(10)

    def _ensure_data(self):
        """Trigger a single conversion if the sensor is in idle mode."""
        if self.is_idle():
            self.trigger_one_shot()
            for _ in range(50):
                if self.data_ready():
                    return
                sleep_ms(2)
            raise OSError("LIS2MDL data ready timeout")

    def magnetic_field_raw(self) -> tuple[int, int, int]:
        """Reads the raw magnetic field (LSB). Same as magnetic_field(), but more explicit."""
        return self.magnetic_field()  # (x,y,z) int16 LSB

    def _status(self) -> int:
        """Reads STATUS_REG (0x67)."""
        return self._read_reg(_LIS2MDL_STATUS_REG)

    def data_ready(self) -> bool:
        """True if a new XYZ triplet is ready (Zyxda bit)."""
        return bool(self._status() & (1 << 3))

    def read_int_source(self) -> int:
        """Reads INT_SOURCE_REG (0x64): source of the interrupt."""
        return self._read_reg(_LIS2MDL_INT_SOURCE_REG)

    def _read_reg(self, reg):
        # Read a byte from a specific register.
        self.i2c.readfrom_mem_into(self.address, reg, self.readbuffer)
        return self.readbuffer[0]

    # --- UNITS, CALIBRATION, MAGNITUDE ---

    _MAG_LSB_TO_uT = 0.15  # 1.5 mG/LSB ≈ 0.15 µT/LSB

    def magnetic_field_ut(self) -> tuple[float, float, float]:
        """Reads the magnetic field in µT, uncalibrated (simple conversion from LSB)."""
        x, y, z = self.magnetic_field()
        return (
            x * self._MAG_LSB_TO_uT,
            y * self._MAG_LSB_TO_uT,
            z * self._MAG_LSB_TO_uT,
        )

    def calibrated_field(self) -> tuple[float, float, float]:
        """Reads the calibrated field (offset/scale per axis), normalized (unitless, ~circle in XY)."""
        return self.calibrate_apply(*self.magnetic_field())

    def magnitude_ut(self) -> float:
        """Total magnetic field strength (µT)."""
        x, y, z = self.magnetic_field_ut()
        return math.sqrt(x * x + y * y + z * z)

    @staticmethod
    def _to_int16(v):
        # Convert an unsigned 16-bit value to a signed 16-bit value.
        return v - 0x10000 if v & 0x8000 else v

    def magnetic_field(self) -> tuple[int, int, int]:
        # Read the raw magnetic field data (X, Y, Z) from the sensor.
        self._ensure_data()
        return self._read_field()

    def _read_field(self):
        """Read the output registers as they are, which clears data_ready()."""
        buf = self.i2c.readfrom_mem(self.address, _LIS2MDL_OUTX_L_REG | 0x80, 6)
        x = self._to_int16((buf[1] << 8) | buf[0])
        y = self._to_int16((buf[3] << 8) | buf[2])
        z = self._to_int16((buf[5] << 8) | buf[4])
        return (x, y, z)

    # --- TEMPERATURE ---

    def read_temperature_raw(self) -> int:
        """Reads the raw temperature (LSB), 8 LSB/°C, absolute offset not guaranteed."""
        self._ensure_data()
        lo = self._read_reg(_LIS2MDL_TEMP_OUT_L_REG)
        hi = self._read_reg(_LIS2MDL_TEMP_OUT_H_REG)
        v = (hi << 8) | lo
        return v - 0x10000 if (v & 0x8000) else v

    def temperature(self) -> float:
        """Temperature in °C (8 LSB/°C + empirical offset).

        The LIS2MDL temperature sensor has no guaranteed absolute zero
        point (see datasheet Table 4).  The offset defaults to 25 °C
        based on empirical observation (confirmed by Zephyr RTOS
        PR #35912).  Use ``set_temp_offset()`` or ``calibrate_temperature()``
        to calibrate against a reference thermometer.
        """
        factory = self._temp_base_offset + self.read_temperature_raw() / _LIS2MDL_TEMP_SENSITIVITY
        return self._temp_gain * factory + self._temp_offset

    def set_temp_offset(self, offset_c: float) -> None:
        """Set a temperature offset in °C (gain remains 1.0).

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
        to match reference values at two temperature points.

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

    # --- IDENTITY & HARDWARE OFFSETS ---

    def device_id(self) -> int:
        """Reads WHO_AM_I (should be 0x40)."""
        return self._read_reg(_LIS2MDL_WHO_AM_I)

    def _read_16(self, reg_l) -> int:
        """Reads a signed 16-bit value from a _L (LSB) register."""
        lo = self._read_reg(reg_l)
        hi = self._read_reg(reg_l + 1)
        v = (hi << 8) | lo
        return v - 0x10000 if (v & 0x8000) else v

    def read_hw_offsets(self) -> tuple[int, int, int]:
        """Reads the hardware offsets (OFFSET_* registers)."""
        ox = self._read_16(_LIS2MDL_OFFSET_X_REG_L)
        oy = self._read_16(_LIS2MDL_OFFSET_Y_REG_L)
        oz = self._read_16(_LIS2MDL_OFFSET_Z_REG_L)
        return (ox, oy, oz)

    def read_calibration(self) -> tuple[float, float, float, float, float, float]:
        # Return the current calibration offsets and scales.
        return (
            self.x_off,
            self.y_off,
            self.z_off,
            self.x_scale,
            self.y_scale,
            self.z_scale,
        )

    # --- DIAGNOSTIC / DUMP ---

    def read_registers(self, start_addr: int, length: int) -> bytes:
        """Dump of consecutive registers (useful for debugging)."""
        return self.i2c.readfrom_mem(self.address, start_addr, length)

    def read_all(self) -> dict[str, tuple[float, float, float] | float]:
        """Grouped reading useful for debug & logs."""
        raw = self.magnetic_field_raw()
        mag_ut = self.magnetic_field_ut()
        cal = self.calibrated_field()
        temp = self.temperature()
        st = self._status()
        return {"raw": raw, "uT": mag_ut, "cal_norm": cal, "tempC": temp, "status": st}

    ##
    #  --- CALIBRATIONS ---
    ##

    def set_calibrate_step(
        self, xoff: float, yoff: float, zoff: float, xscale: float, yscale: float, zscale: float
    ) -> None:
        # Set the calibration offsets and scales manually.
        self.x_off = xoff
        self.y_off = yoff
        self.z_off = zoff
        self.x_scale = xscale
        self.y_scale = yscale
        self.z_scale = zscale

    def calibrate_minmax_2d(self, samples: int = 300, delay_ms: int = 20) -> None:
        """
        MIN/MAX calibration while flat (XY only).
        Slowly rotate the board FLAT during acquisition.
        Updates x_off, y_off, x_scale, y_scale (leaves Z unchanged).
        All or nothing: ValueError for samples < 1, and a failed read raises
        OSError before the calibration changes.
        """
        if samples < 1:
            raise ValueError("samples must be >= 1")
        xmin = ymin = 1e9
        xmax = ymax = -1e9

        for _ in range(samples):
            x, y, _ = self.magnetic_field()
            xmin = min(xmin, x)
            xmax = max(xmax, x)
            ymin = min(ymin, y)
            ymax = max(ymax, y)
            sleep_ms(delay_ms)

        self.x_off = (xmax + xmin) / 2.0
        self.y_off = (ymax + ymin) / 2.0
        self.x_scale = (xmax - xmin) / 2.0 or 1.0
        self.y_scale = (ymax - ymin) / 2.0 or 1.0
        # Option: normalize XY to the same average radius for a better 2D compass
        avg = (self.x_scale + self.y_scale) / 2.0
        self.x_scale = avg if self.x_scale != 0 else 1.0
        self.y_scale = avg if self.y_scale != 0 else 1.0

    def calibrate_minmax_3d(self, samples: int = 600, delay_ms: int = 20) -> None:
        """
        MIN/MAX calibration on 3 axes (rotate the board in ALL directions).
        Updates offsets + scales for X, Y, Z.
        All or nothing: ValueError for samples < 1, and a failed read raises
        OSError before the calibration changes.
        """
        if samples < 1:
            raise ValueError("samples must be >= 1")
        xmin = ymin = zmin = 1e9
        xmax = ymax = zmax = -1e9

        for _ in range(samples):
            x, y, z = self.magnetic_field()
            xmin = min(xmin, x)
            xmax = max(xmax, x)
            ymin = min(ymin, y)
            ymax = max(ymax, y)
            zmin = min(zmin, z)
            zmax = max(zmax, z)
            sleep_ms(delay_ms)

        self.x_off = (xmax + xmin) / 2.0
        self.y_off = (ymax + ymin) / 2.0
        self.z_off = (zmax + zmin) / 2.0

        self.x_scale = (xmax - xmin) / 2.0 or 1.0
        self.y_scale = (ymax - ymin) / 2.0 or 1.0
        self.z_scale = (zmax - zmin) / 2.0 or 1.0

    def calibrate_apply(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """
        Applies the current calibration (offset + scale per axis, 1 for a scale of 0).
        Returns normalized ~unitless values.
        """
        xc = (x - self.x_off) / (self.x_scale or 1.0)
        yc = (y - self.y_off) / (self.y_scale or 1.0)
        zc = (z - self.z_off) / (self.z_scale or 1.0)
        return xc, yc, zc

    def calibrate_quality(
        self, samples_check: int = 200, delay_ms: int = 10
    ) -> dict[str, tuple[float, float] | float]:
        """
        Evaluates the quality of the current calibration over a short sample.
        Returns a dict with useful metrics: center (mean), anisotropy, XY radius dispersion.
        (Move the board a bit while flat during the measurement.)
        """
        xs = []
        ys = []
        zs = []
        for _ in range(samples_check):
            x, y, z = self.magnetic_field()
            xc, yc, zc = self.calibrate_apply(x, y, z)
            xs.append(xc)
            ys.append(yc)
            zs.append(zc)
            sleep_ms(delay_ms)

        # Means (residual center)
        mx = sum(xs) / len(xs)
        my = sum(ys) / len(ys)
        mz = sum(zs) / len(zs)

        # Radius dispersion in the XY plane

        radii = [math.sqrt(x * x + y * y) for x, y in zip(xs, ys)]
        r_mean = sum(radii) / len(radii)
        r_var = sum((r - r_mean) ** 2 for r in radii) / len(radii)
        r_std = math.sqrt(r_var)

        # Simple anisotropy via standard deviations per axis
        def _std(arr, mean):
            v = sum((a - mean) ** 2 for a in arr) / len(arr)
            return math.sqrt(v)

        sx = _std(xs, mx)
        sy = _std(ys, my)
        sz = _std(zs, mz)
        aniso_xy = max(sx, sy) / (min(sx, sy) + 1e-9)

        return {
            "mean_xy": (mx, my),
            "mean_z": mz,
            "std_xy": (sx, sy),
            "std_z": sz,
            "r_mean_xy": r_mean,
            "r_std_xy": r_std,
            "anisotropy_xy": aniso_xy,  # ideal ≈ 1.0
        }

    def calibrate_reset(self) -> None:
        """Resets to a 'neutral' calibration (useful before re-calibrating)."""
        self.x_off = self.y_off = self.z_off = 0.0
        self.x_scale = self.y_scale = self.z_scale = 1.0

    def calibrate_step(self) -> None:
        # Simple alias to calibrate_minmax_3d
        return self.calibrate_minmax_3d()

    # Smallest plausible range (max - min, i.e. 2 x scale) of one axis after a
    # min/max calibration, in LSB: about 30 uT at 1.5 mG/LSB. The Earth field
    # spans about 2 x 300 LSB per axis on a board turned in every direction; an
    # unturned board only spans the noise. Same threshold as
    # SteamiConfig.MIN_MAGNETOMETER_RANGE_LSB.
    MIN_CALIBRATION_RANGE_LSB = 200

    def unturned_axis(self, flat: bool = False) -> "Lis2mdlAxis | None":
        """Return the first axis the board was not turned enough on, or None.

        ``"X"``, ``"Y"`` or ``"Z"`` when the range of that axis (2 x scale, in
        LSB) after the last calibration is under ``MIN_CALIBRATION_RANGE_LSB``,
        or NaN. ``flat=True`` checks X and Y only, after calibrate_minmax_2d(),
        which leaves Z unchanged.
        """
        scales = (("X", self.x_scale), ("Y", self.y_scale), ("Z", self.z_scale))
        for axis, scale in scales[:2] if flat else scales:
            # Written so that NaN is refused too: every comparison with NaN is False.
            if not 2 * scale >= self.MIN_CALIBRATION_RANGE_LSB:
                return axis
        return None

    ##
    # --- Heading functions ---
    ##

    # angle filter via vector averaging (robust around 0/360)
    _hf_alpha = 0.0
    _hf_cos = None
    _hf_sin = None

    def set_heading_filter(self, alpha: float) -> None:
        """
        alpha=0 -> no filtering. 0.1..0.3 = light/medium smoothing.
        Filter by averaging cos/sin to avoid artifacts at 0/360°.
        """
        self._hf_alpha = max(0.0, min(1.0, alpha))
        self._hf_cos = None
        self._hf_sin = None

    @staticmethod
    def _normalize_deg(a):
        full_turn = 360.0
        a = a % full_turn
        # a tiny negative angle can round to exactly 360.0: never return it
        return 0.0 if a >= full_turn else a

    def _apply_heading_offsets(self, angle_deg):
        angle_deg = angle_deg + self._heading_offset_deg + self._declination_deg
        return self._normalize_deg(angle_deg)

    def _filter_heading(self, angle_deg):
        """Filters the angle via vector averaging; returns filtered angle (or raw if alpha=0)."""
        if self._hf_alpha <= 0.0:
            return angle_deg

        c = math.cos(math.radians(angle_deg))
        s = math.sin(math.radians(angle_deg))
        if self._hf_cos is None or self._hf_sin is None:
            self._hf_cos, self._hf_sin = c, s
        else:
            a = self._hf_alpha
            self._hf_cos = (1.0 - a) * self._hf_cos + a * c
            self._hf_sin = (1.0 - a) * self._hf_sin + a * s
            # light normalization to avoid amplitude drift
            norm_threshold = 1e-6
            norm = math.sqrt(self._hf_cos * self._hf_cos + self._hf_sin * self._hf_sin)
            if norm > norm_threshold:
                self._hf_cos /= norm
                self._hf_sin /= norm
        ang = math.degrees(math.atan2(self._hf_sin, self._hf_cos))
        return self._normalize_deg(ang)

    def heading_from_vectors(self, x: float, y: float, z: float, calibrated: bool = True) -> float:
        """
        Computes the flat heading (0..360°, never 360), clockwise from north.
        Board flat, screen up: the top edge of the screen (the edge with the
        USB connector, which is on the back of the board) is the reference
        direction.
        - calibrated=True: applies offset/scale per axis (recommended)
        - flat only (uses XY)
        """

        if calibrated:
            x = (x - self.x_off) / (self.x_scale or 1.0)
            y = (y - self.y_off) / (self.y_scale or 1.0)
        # Clockwise from north (measured on a V1c, issue #434): atan2(-X, Y),
        # with Y towards the top of the screen. North -> 0, east -> 90.
        ang = math.degrees(math.atan2(-x, y))
        ang = self._apply_heading_offsets(ang)
        return self._filter_heading(ang)

    def heading_flat_only(self) -> float:
        """
        Reads the sensor and returns the angle (0..360°) assuming the board is FLAT.
        Uses XY (no tilt compensation).
        """
        x, y, z = self.magnetic_field()
        return self.heading_from_vectors(x, y, z, calibrated=True)

    # Board frame: R right of the screen, T top of the screen (the edge with
    # the USB connector, which is on the back of the board), U out of the
    # screen. LIS2MDL: X = R, Y = T (measured, #434), Z = _MAG_Z_SIGN * U.
    # ISM330DL: X = -T, Y = -R, Z = -U.
    # _MAG_Z_SIGN measured on a V1c on 2026-11-28 (MPY#344): with +1, the
    # tilted heading was off by 40 to 55 degrees in roll.
    _MAG_Z_SIGN = -1

    def heading_from_vectors_tilt(
        self,
        x: float,
        y: float,
        z: float,
        ax: float,
        ay: float,
        az: float,
        calibrated: bool = True,
    ) -> float:
        """
        Tilt-compensated heading (0..360°, never 360), clockwise from north,
        of the top of the screen. x, y, z: LIS2MDL field; ax, ay, az: ISM330DL
        acceleration in g (screen up and flat: about 0, 0, -1).
        Equals heading_from_vectors() when the board is flat; nan without
        gravity. Needs a 3D calibration (calibrate_minmax_3d): after a 2D one
        Z is not calibrated and the result is meaningless. Valid up to about
        60° of tilt.
        """
        g = math.sqrt(ax * ax + ay * ay + az * az)
        if not g > 0.0:
            return float("nan")
        if calibrated:
            x = (x - self.x_off) / (self.x_scale or 1.0)
            y = (y - self.y_off) / (self.y_scale or 1.0)
            z = (z - self.z_off) / (self.z_scale or 1.0)
        ur, ut, uu = -ay / g, -ax / g, -az / g  # up vector, board frame
        bu = self._MAG_Z_SIGN * z
        dot = x * ur + y * ut + bu * uu
        # East = b x u and north = u x east, read along T. Flat: atan2(-x, y).
        ang = math.degrees(math.atan2(bu * ur - x * uu, y - ut * dot))
        ang = self._apply_heading_offsets(ang)
        return self._filter_heading(ang)

    def heading_with_tilt_compensation(self, read_accel: "Lis2mdlReadAccel") -> float:
        """
        Reads the field and read_accel() -> (ax, ay, az) in g on the ISM330DL
        axes, and returns heading_from_vectors_tilt().
        """
        x, y, z = self.magnetic_field()
        ax, ay, az = read_accel()
        return self.heading_from_vectors_tilt(x, y, z, ax, ay, az)

    def direction_label(self, angle: float | None = None) -> "Lis2mdlDirection":
        """Returns N/NE/E/... ; if angle=None, reads heading_flat_only().

        Sectors are centred on the points: "N" covers [337.5, 22.5).
        """
        if angle is None:
            angle = self.heading_flat_only()
        dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
        idx = int((angle + 22.5) // 45) % 8
        return dirs[idx]

    ##
    # --- Power/reset functions ---
    ##

    def get_mode(self) -> "Lis2mdlMode":
        """Returns the current mode from MD1..0 (CFG_REG_A)."""
        r = self._read_reg(_LIS2MDL_CFG_REG_A)
        md = r & 0b11
        return {0b00: "continuous", 0b01: "single", 0b11: "idle"}.get(md, "idle")

    def power_off(self) -> None:
        """Switches to IDLE mode (low power)."""
        r = self._read_reg(_LIS2MDL_CFG_REG_A)
        r = (r & ~0b11) | 0b11  # MD1..0 = 11
        self._write_reg(_LIS2MDL_CFG_REG_A, r)

    def power_on(self, mode: "Lis2mdlPowerOnMode" = "continuous") -> None:
        """Power on the sensor: 'continuous' (default) or 'single'."""
        md = {"continuous": 0b00, "single": 0b01}.get(mode)
        if md is None:
            raise ValueError("invalid mode")
        r = self._read_reg(_LIS2MDL_CFG_REG_A)
        r = (r & ~0b11) | md
        self._write_reg(_LIS2MDL_CFG_REG_A, r)

    def soft_reset(self, wait_ms: int = 10) -> None:
        """
        SOFT_RST (bit5) in CFG_REG_A.
        The bit auto-clears; after reset, the sensor returns to default values (idle mode expected).
        """
        self._end_measurement()
        r = self._read_reg(_LIS2MDL_CFG_REG_A)
        r |= 1 << 5  # SOFT_RST
        self._write_reg(_LIS2MDL_CFG_REG_A, r)
        sleep_ms(wait_ms)

    def reboot(self, wait_ms: int = 10) -> None:
        """
        REBOOT (bit6) in CFG_REG_A: reload internal registers.
        The bit auto-clears.
        """
        r = self._read_reg(_LIS2MDL_CFG_REG_A)
        r |= 1 << 6  # REBOOT
        self._write_reg(_LIS2MDL_CFG_REG_A, r)
        sleep_ms(wait_ms)

    def is_idle(self) -> bool:
        """True if the sensor is in IDLE mode (MD1..0 == 11)."""
        return (self._read_reg(_LIS2MDL_CFG_REG_A) & 0b11) == 0b11
