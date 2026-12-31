class SCD4XError(OSError):
    """Base exception for the SCD4x driver."""


class SCD4XNotFound(SCD4XError):
    """No sensor answers at the I2C address."""


class SCD4XCommunicationError(SCD4XError):
    """The sensor refused a transfer (NACK) or the bus failed."""


class SCD4XCRCError(SCD4XError):
    """A word came with a wrong checksum."""


class SCD4XTimeout(SCD4XError):
    """No measurement within the expected time."""


class SCD4XStateError(SCD4XError):
    """The sensor cannot take this command now: it is measuring, or asleep."""


class SCD4XNotSupported(SCD4XError):
    """This variant does not have the command (single shot on an SCD40)."""


class SCD4XCalibrationError(SCD4XError):
    """The forced calibration failed: the sensor had not measured before."""
