"""
Constants for the Sensirion SCD40, SCD41 and SCD43 CO2 sensors.

Source: "SCD4x" datasheet, version 1.7, April 2025 (page numbers below).
"""

from micropython import const

SCD4X_I2C_ADDR = const(0x62)  # p. 7, table 8

# Sensor variants: bits 15 to 12 of get_sensor_variant (p. 18, table 31)
VARIANT_SCD40 = const(0x0)
VARIANT_SCD41 = const(0x1)
VARIANT_SCD43 = const(0x5)
VARIANT_SHIFT = const(12)

# Update periods of the two periodic modes, in seconds (p. 9 and 15)
PERIOD_5_S = const(5)
PERIOD_30_S = const(30)

# Commands (p. 8, table 9)
CMD_START_PERIODIC = const(0x21B1)
CMD_START_LOW_POWER_PERIODIC = const(0x21AC)
CMD_STOP_PERIODIC = const(0x3F86)
CMD_READ_MEASUREMENT = const(0xEC05)
CMD_GET_DATA_READY = const(0xE4B8)
CMD_MEASURE_SINGLE_SHOT = const(0x219D)
CMD_SET_TEMPERATURE_OFFSET = const(0x241D)
CMD_GET_TEMPERATURE_OFFSET = const(0x2318)
CMD_SET_ALTITUDE = const(0x2427)
CMD_GET_ALTITUDE = const(0x2322)
CMD_AMBIENT_PRESSURE = const(0xE000)  # one code: written with a word, or read
CMD_FORCED_CALIBRATION = const(0x362F)
CMD_SET_ASC_ENABLED = const(0x2416)
CMD_GET_ASC_ENABLED = const(0x2313)
CMD_SET_ASC_TARGET = const(0x243A)
CMD_GET_ASC_TARGET = const(0x233F)
CMD_SET_ASC_INITIAL_PERIOD = const(0x2445)
CMD_GET_ASC_INITIAL_PERIOD = const(0x2340)
CMD_SET_ASC_STANDARD_PERIOD = const(0x244E)
CMD_GET_ASC_STANDARD_PERIOD = const(0x234B)
CMD_PERSIST_SETTINGS = const(0x3615)
CMD_GET_SERIAL_NUMBER = const(0x3682)
CMD_SELF_TEST = const(0x3639)
CMD_FACTORY_RESET = const(0x3632)
CMD_REINIT = const(0x3646)
CMD_GET_VARIANT = const(0x202F)
CMD_POWER_DOWN = const(0x36E0)
CMD_WAKE_UP = const(0x36F6)

# Execution times in milliseconds (p. 8, table 9): no other command, and no
# read of the answer, before the end.
DELAY_DEFAULT_MS = const(1)
DELAY_STOP_MS = const(500)
DELAY_FORCED_CALIBRATION_MS = const(400)
DELAY_PERSIST_MS = const(800)
DELAY_SELF_TEST_MS = const(10000)
DELAY_FACTORY_RESET_MS = const(1200)
DELAY_REINIT_MS = const(30)
DELAY_SINGLE_SHOT_MS = const(5000)
DELAY_WAKE_UP_MS = const(30)

# Driver choices, not in the datasheet
POLL_MS = const(20)
SINGLE_SHOT_MARGIN_MS = const(1000)

# get_data_ready_status: 0 in these bits means "not ready" (p. 16, table 25)
DATA_READY_MASK = const(0x07FF)

# perform_forced_recalibration (p. 13, table 19)
FORCED_CALIBRATION_FAILED = const(0xFFFF)
FORCED_CALIBRATION_ZERO = const(0x8000)

# Checksum of each word (p. 23, table 40)
CRC8_POLYNOMIAL = const(0x31)
CRC8_INIT = const(0xFF)

# Accepted settings
MAX_SELF_HEATING_OFFSET_C = const(20)  # recommended range 0 to 20 (p. 10)
MAX_ALTITUDE_M = const(3000)  # p. 11
MIN_PRESSURE_HPA = const(700)  # p. 12
MAX_PRESSURE_HPA = const(1200)
MIN_REFERENCE_PPM = const(400)  # specified measurement range (p. 1)
MAX_REFERENCE_PPM = const(5000)
ASC_PERIOD_STEP_H = const(4)  # p. 21 and 22
