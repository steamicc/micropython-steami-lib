import json

# Map sensor class names to short JSON keys to save space.
# "hts221" is a legacy name: no board has an HTS221 (the chip at 0x5F is the
# WSEN-HIDS), but older calibration tools stored its calibration under "hts".
# It stays so that existing config zones can still be read.
_SENSOR_KEYS = {
    "hts221": "hts",
    "lis2mdl": "mag",
    "ism330dl": "ism",
    "wsen_hids": "hid",
    "wsen_pads": "pad",
    "bme280": "bme",
}

# Reverse map: short key -> sensor name.
_KEY_SENSORS = {v: k for k, v in _SENSOR_KEYS.items()}

# Size of the DAPLink config zone (daplink_bridge CONFIG_SIZE). The JSON must
# be shorter, as in the Arduino library.
_CONFIG_SIZE = 1024

# A float of the config zone is below 2^31, as in the Arduino library.
_FLOAT_LIMIT = 2147483648.0


def _is_storable(value: object) -> bool:
    """False for NaN, an infinite float, or 2^31 and more, alone or in a dict.

    No calibration has such a value, and the config zone cannot hold it: its
    text is not valid JSON, or the Arduino library cannot write it.
    """
    if isinstance(value, dict):
        return all(_is_storable(v) for v in value.values())
    # Every comparison with NaN is False.
    return not isinstance(value, float) or abs(value) < _FLOAT_LIMIT


class SteamiConfigSaveError(OSError):
    """Raised by ``SteamiConfig.save()``: ``reason`` says why.

    The config zone is flash: ``save()`` has to erase it before it writes
    it. ``zone_may_be_empty`` is True when the failure came after the erase
    started (``ERASE_FAILED``, ``WRITE_FAILED``): the stored settings may be
    lost. They are still in memory, so call ``save()`` again.
    """

    NO_CONFIG_ZONE = "no_config_zone"
    TOO_LARGE = "too_large"
    INVALID_VALUE = "invalid_value"
    ERASE_FAILED = "erase_failed"
    WRITE_FAILED = "write_failed"

    _TEXTS = {
        NO_CONFIG_ZONE: "no DAPLink config zone, nothing written",
        TOO_LARGE: "the settings do not fit in the config zone, nothing written",
        INVALID_VALUE: "a calibration is not a valid number, nothing written",
        ERASE_FAILED: "the erase of the config zone failed, the zone may be partly erased",
        WRITE_FAILED: "the write failed after the erase, the config zone is empty or partial",
    }

    def __init__(self, reason: "SteamiConfigSaveReason") -> None:
        super().__init__(self._TEXTS[reason])
        self.reason = reason
        self.zone_may_be_empty = reason in (self.ERASE_FAILED, self.WRITE_FAILED)


class SteamiConfig(object):
    """Persistent configuration stored in the DAPLink F103 config zone.

    Data is serialised as compact JSON and written via
    ``DaplinkBridge.write_config()`` / ``read_config()``.

    Args:
        bridge: a ``DaplinkBridge`` instance.
    """

    def __init__(self, bridge: "DaplinkBridge") -> None:
        self._bridge = bridge
        self._data = {}

    # --------------------------------------------------
    # Persistence
    # --------------------------------------------------

    def load(self) -> None:
        """Load configuration from the config zone.

        Falls back to empty config if the zone contains invalid JSON.
        """
        raw = self._bridge.read_config()
        if raw:
            try:
                self._data = json.loads(raw)
            except (ValueError, TypeError):
                self._data = {}
        else:
            self._data = {}

    def load_strict(self) -> None:
        """Load configuration from the config zone, refusing invalid JSON.

        Like ``load()``, but a zone that does not hold a JSON object raises
        ``ValueError`` and leaves the settings in memory unchanged, instead
        of giving an empty config that ``save()`` would write over the
        other settings (``bool load()`` of the Arduino ``SteamiConfig``).
        An empty zone gives an empty config.
        """
        raw = self._bridge.read_config()
        data = {}
        if raw:
            try:
                data = json.loads(raw)
            except TypeError:
                raise ValueError("the config zone does not hold valid JSON") from None
            if not isinstance(data, dict):
                raise ValueError("the config zone does not hold a JSON object")
        self._data = data

    def is_empty(self) -> bool:
        """True when no value is set: an empty zone, but also a failed read.

        Check it before ``save()`` replaces a zone (``isEmpty()`` of the
        Arduino ``SteamiConfig``).
        """
        return not self._data

    def save(self) -> None:
        """Erase the config zone, then write the current compact JSON.

        Every check that can fail without touching the zone (values, size,
        config zone) runs before the erase. Raises ``SteamiConfigSaveError`` (an
        ``OSError``) with the reason on failure.
        """
        if not _is_storable(self._data):
            raise SteamiConfigSaveError(SteamiConfigSaveError.INVALID_VALUE)
        data = json.dumps(self._data, separators=(",", ":")).encode()
        if len(data) >= _CONFIG_SIZE:
            raise SteamiConfigSaveError(SteamiConfigSaveError.TOO_LARGE)
        if not self._bridge.has_config_zone():
            raise SteamiConfigSaveError(SteamiConfigSaveError.NO_CONFIG_ZONE)
        try:
            self._bridge.clear_config()
        except OSError:
            raise SteamiConfigSaveError(SteamiConfigSaveError.ERASE_FAILED) from None
        try:
            self._bridge.write_config(data)
        except (OSError, ValueError):
            raise SteamiConfigSaveError(SteamiConfigSaveError.WRITE_FAILED) from None

    # --------------------------------------------------
    # Board info
    # --------------------------------------------------

    @property
    def board_revision(self) -> int | None:
        """Board hardware revision number, or None."""
        return self._data.get("rev")

    @board_revision.setter
    def board_revision(self, value: int | None) -> None:
        if value is None:
            self._data.pop("rev", None)
        else:
            self._data["rev"] = int(value)

    @property
    def board_name(self) -> str | None:
        """Board name string, or None."""
        return self._data.get("name")

    @board_name.setter
    def board_name(self, value: str | None) -> None:
        if value is None:
            self._data.pop("name", None)
        else:
            self._data["name"] = str(value)

    # --------------------------------------------------
    # Temperature calibration
    # --------------------------------------------------

    def set_temperature_calibration(
        self, sensor: "SteamiConfigSensor", gain: float = 1.0, offset: float = 0.0
    ) -> None:
        """Store temperature calibration for a sensor.

        Args:
            sensor: sensor name (e.g. ``"wsen_hids"``, ``"wsen_pads"``).
            gain: multiplicative gain factor.
            offset: additive offset in degrees Celsius.
        """
        key = _SENSOR_KEYS.get(sensor)
        if key is None:
            raise ValueError("unknown sensor: {}".format(sensor))
        tc = self._data.get("tc")
        if tc is None:
            tc = {}
            self._data["tc"] = tc
        tc[key] = {"g": gain, "o": offset}

    def get_temperature_calibration(self, sensor: "SteamiConfigSensor") -> dict[str, float] | None:
        """Return temperature calibration for a sensor.

        Returns:
            dict with ``"gain"`` and ``"offset"`` keys, or None.
        """
        key = _SENSOR_KEYS.get(sensor)
        if key is None:
            raise ValueError("unknown sensor: {}".format(sensor))
        tc = self._data.get("tc")
        if tc is None:
            return None
        entry = tc.get(key)
        if entry is None:
            return None
        return {"gain": entry["g"], "offset": entry["o"]}

    def clear_temperature_calibration(self, sensor: "SteamiConfigSensor") -> None:
        """Remove the temperature calibration of a sensor, if any.

        Args:
            sensor: sensor name (e.g. ``"wsen_hids"``, ``"hts221"``).
        """
        key = _SENSOR_KEYS.get(sensor)
        if key is None:
            raise ValueError("unknown sensor: {}".format(sensor))
        tc = self._data.get("tc")
        if tc is not None:
            tc.pop(key, None)
            if not tc:
                del self._data["tc"]

    def apply_temperature_calibration(
        self, sensor_instance: "BME280 | ISM330DL | LIS2MDL | WSEN_HIDS | WSEN_PADS"
    ) -> None:
        """Apply stored calibration to a sensor instance.

        The sensor class name is used to look up calibration data.
        The instance must have ``_temp_gain`` and ``_temp_offset``
        attributes (all STeaMi temperature sensors do).

        Args:
            sensor_instance: a driver instance (e.g. ``WSEN_HIDS``).
        """
        class_name = type(sensor_instance).__name__.lower()
        if class_name not in _SENSOR_KEYS:
            return
        cal = self.get_temperature_calibration(class_name)
        if cal is None:
            return
        sensor_instance._temp_gain = cal["gain"]
        sensor_instance._temp_offset = cal["offset"]

    # --------------------------------------------------
    # Magnetometer calibration
    # --------------------------------------------------

    def set_magnetometer_calibration(
        self,
        hard_iron_x: float = 0.0,
        hard_iron_y: float = 0.0,
        hard_iron_z: float = 0.0,
        soft_iron_x: float = 1.0,
        soft_iron_y: float = 1.0,
        soft_iron_z: float = 1.0,
    ) -> None:
        """Store magnetometer hard-iron and soft-iron calibration.

        Args:
            hard_iron_x: X-axis hard-iron offset.
            hard_iron_y: Y-axis hard-iron offset.
            hard_iron_z: Z-axis hard-iron offset.
            soft_iron_x: X-axis soft-iron scale factor.
            soft_iron_y: Y-axis soft-iron scale factor.
            soft_iron_z: Z-axis soft-iron scale factor.
        """
        self._data["cm"] = {
            "hx": hard_iron_x,
            "hy": hard_iron_y,
            "hz": hard_iron_z,
            "sx": soft_iron_x,
            "sy": soft_iron_y,
            "sz": soft_iron_z,
        }

    def get_magnetometer_calibration(self) -> dict[str, float] | None:
        """Return magnetometer calibration data.

        Returns:
            dict with hard_iron_x/y/z and soft_iron_x/y/z keys, or None.
        """
        cm = self._data.get("cm")
        if cm is None:
            return None
        return {
            "hard_iron_x": cm.get("hx", 0.0),
            "hard_iron_y": cm.get("hy", 0.0),
            "hard_iron_z": cm.get("hz", 0.0),
            "soft_iron_x": cm.get("sx", 1.0),
            "soft_iron_y": cm.get("sy", 1.0),
            "soft_iron_z": cm.get("sz", 1.0),
        }

    # Smallest plausible range (max - min, i.e. 2 x soft iron scale) of one
    # LIS2MDL axis after a min/max calibration: about 30 uT at 1.5 mG/LSB.
    # Turning the board in every direction spans about 2 x 300 LSB per axis
    # for the Earth field; an unturned board only spans the noise.
    MIN_MAGNETOMETER_RANGE_LSB = 200

    @staticmethod
    def unturned_magnetometer_axis(
        soft_iron_x: float, soft_iron_y: float, soft_iron_z: float
    ) -> "MagnetometerAxis | None":
        """Return the first axis the board was not turned enough on, or None.

        ``"X"``, ``"Y"`` or ``"Z"`` when the range of that axis (2 x soft
        iron scale, in LSB) is under ``MIN_MAGNETOMETER_RANGE_LSB``, or NaN (refused too):
        that calibration must not be saved.
        """
        for axis, scale in (("X", soft_iron_x), ("Y", soft_iron_y), ("Z", soft_iron_z)):
            # Written so that NaN is refused too: every comparison with NaN is False.
            if not 2 * scale >= SteamiConfig.MIN_MAGNETOMETER_RANGE_LSB:
                return axis
        return None

    def apply_magnetometer_calibration(self, lis2mdl_instance: "LIS2MDL") -> None:
        """Apply stored magnetometer calibration to a LIS2MDL instance.

        The instance must have x_off/y_off/z_off and x_scale/y_scale/z_scale
        attributes.  Only applies to LIS2MDL instances.

        Args:
            lis2mdl_instance: a LIS2MDL driver instance.
        """
        if type(lis2mdl_instance).__name__.lower() != "lis2mdl":
            return
        cal = self.get_magnetometer_calibration()
        if cal is None:
            return
        lis2mdl_instance.x_off = cal["hard_iron_x"]
        lis2mdl_instance.y_off = cal["hard_iron_y"]
        lis2mdl_instance.z_off = cal["hard_iron_z"]
        lis2mdl_instance.x_scale = cal["soft_iron_x"]
        lis2mdl_instance.y_scale = cal["soft_iron_y"]
        lis2mdl_instance.z_scale = cal["soft_iron_z"]

    # --------------------------------------------------
    # Accelerometer calibration
    # --------------------------------------------------

    def set_accelerometer_calibration(
        self, ox: float = 0.0, oy: float = 0.0, oz: float = 0.0
    ) -> None:
        """Store accelerometer bias offsets (in g).

        Args:
            ox: X-axis offset
            oy: Y-axis offset
            oz: Z-axis offset
        """
        self._data["ca"] = {
            "ox": float(ox),
            "oy": float(oy),
            "oz": float(oz),
        }

    def get_accelerometer_calibration(self) -> dict[str, float] | None:
        """Return accelerometer calibration offsets.

        Returns:
            dict with ox, oy, oz or None
        """
        cal = self._data.get("ca")
        if cal is None:
            return None

        return {
            "ox": cal.get("ox", 0.0),
            "oy": cal.get("oy", 0.0),
            "oz": cal.get("oz", 0.0),
        }

    def apply_accelerometer_calibration(self, ism330dl_instance: "ISM330DL") -> None:
        """Apply stored accelerometer calibration to an ISM330DL instance."""
        if type(ism330dl_instance).__name__.lower() != "ism330dl":
            return

        cal = self.get_accelerometer_calibration()
        if cal is None:
            return

        ism330dl_instance.set_accel_offset(
            cal["ox"],
            cal["oy"],
            cal["oz"],
        )

    # --------------------------------------------------
    # Microphone calibration
    # --------------------------------------------------

    def set_microphone_calibration(self, offset: float = 0.0) -> None:
        """Store the dB SPL offset of the IMP34DT05 microphone (key "mi")."""
        self._data["mi"] = {"o": float(offset)}

    def get_microphone_calibration(self) -> dict[str, float] | None:
        """Return {"offset": dB}, or None when absent or without a numeric "o"."""
        mi = self._data.get("mi")
        o = mi.get("o") if isinstance(mi, dict) else None
        if isinstance(o, bool) or not isinstance(o, (int, float)):
            return None
        return {"offset": float(o)}

    def clear_microphone_calibration(self) -> None:
        """Remove the microphone calibration, if any."""
        self._data.pop("mi", None)

    def apply_microphone_calibration(self, imp34dt05_instance: "IMP34DT05") -> bool:
        """Set the stored offset as the level offset of an IMP34DT05 driver.

        Returns:
            True when applied, False when no calibration is stored.
        """
        cal = self.get_microphone_calibration()
        if cal is None:
            return False
        imp34dt05_instance.set_level_offset(cal["offset"])
        return True

    # --------------------------------------------------
    # Boot counter
    # --------------------------------------------------

    def set_boot_count(self, count: int) -> None:
        """Store the number of times the board has booted."""
        self._data["bc"] = int(count)

    def get_boot_count(self) -> int | None:
        """Return the stored boot count, or None."""
        return self._data.get("bc")

    def increment_boot_count(self) -> None:
        """Increment the stored boot count by 1."""
        count = self.get_boot_count()
        if count is None:
            count = 0
        self.set_boot_count(count + 1)
