from micropython import const

# I2C addresses
BME280_I2C_ADDR_LOW = const(0x76)   # SDO → GND
BME280_I2C_ADDR_HIGH = const(0x77)  # SDO → VDDIO
BME280_I2C_DEFAULT_ADDR = const(0x76)

# Device identification
BME280_CHIP_ID = const(0x60)

# Oversampling
OSRS_SKIP = const(0x00)
OSRS_X1 = const(0x01)
OSRS_X2 = const(0x02)
OSRS_X4 = const(0x03)
OSRS_X8 = const(0x04)
OSRS_X16 = const(0x05)

# ctrl_meas bit positions
OSRS_T_SHIFT = const(5)
OSRS_P_SHIFT = const(2)

# IIR filter coefficients (config register bits 4:2)
FILTER_OFF = const(0x00)
FILTER_2 = const(0x01)
FILTER_4 = const(0x02)
FILTER_8 = const(0x03)
FILTER_16 = const(0x04)
FILTER_SHIFT = const(2)

# Standby time (config register bits 7:5)
STANDBY_0_5_MS = const(0x00)
STANDBY_62_5_MS = const(0x01)
STANDBY_125_MS = const(0x02)
STANDBY_250_MS = const(0x03)
STANDBY_500_MS = const(0x04)
STANDBY_1000_MS = const(0x05)
STANDBY_SHIFT = const(5)
