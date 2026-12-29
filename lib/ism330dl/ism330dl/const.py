from micropython import const

# ---------------------------------------------------------------------
# I2C addresses / identity
# ---------------------------------------------------------------------
ISM330DL_I2C_ADDR_LOW = const(0x6A)
ISM330DL_I2C_ADDR_HIGH = const(0x6B)
ISM330DL_I2C_DEFAULT_ADDR = ISM330DL_I2C_ADDR_HIGH
ISM330DL_WHO_AM_I_VALUE = const(0x6A)

# ---------------------------------------------------------------------
# Accelerometer ODR
# ---------------------------------------------------------------------
ACCEL_ODR_POWER_DOWN = const(0x00)
ACCEL_ODR_12_5HZ = const(0x01)
ACCEL_ODR_26HZ = const(0x02)
ACCEL_ODR_52HZ = const(0x03)
ACCEL_ODR_104HZ = const(0x04)
ACCEL_ODR_208HZ = const(0x05)
ACCEL_ODR_416HZ = const(0x06)
ACCEL_ODR_833HZ = const(0x07)
ACCEL_ODR_1660HZ = const(0x08)

ACCEL_ODR_VALUES = (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08)

# ---------------------------------------------------------------------
# Accelerometer full scale
# ---------------------------------------------------------------------
ACCEL_FS_2G = const(2)
ACCEL_FS_4G = const(4)
ACCEL_FS_8G = const(8)
ACCEL_FS_16G = const(16)

ACCEL_FS_BITS = {
    ACCEL_FS_2G: 0x00,
    ACCEL_FS_16G: 0x01,
    ACCEL_FS_4G: 0x02,
    ACCEL_FS_8G: 0x03,
}

ACCEL_SENSITIVITY_MG = {
    ACCEL_FS_2G: 0.061,
    ACCEL_FS_4G: 0.122,
    ACCEL_FS_8G: 0.244,
    ACCEL_FS_16G: 0.488,
}

# ---------------------------------------------------------------------
# Gyroscope ODR
# ---------------------------------------------------------------------
GYRO_ODR_POWER_DOWN = const(0x00)
GYRO_ODR_12_5HZ = const(0x01)
GYRO_ODR_26HZ = const(0x02)
GYRO_ODR_52HZ = const(0x03)
GYRO_ODR_104HZ = const(0x04)
GYRO_ODR_208HZ = const(0x05)
GYRO_ODR_416HZ = const(0x06)
GYRO_ODR_833HZ = const(0x07)
GYRO_ODR_1660HZ = const(0x08)

GYRO_ODR_VALUES = (0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08)

# ---------------------------------------------------------------------
# Gyroscope full scale
# ---------------------------------------------------------------------
GYRO_FS_125DPS = const(125)
GYRO_FS_250DPS = const(250)
GYRO_FS_500DPS = const(500)
GYRO_FS_1000DPS = const(1000)
GYRO_FS_2000DPS = const(2000)

GYRO_FS_BITS = {
    GYRO_FS_250DPS: 0x00,
    GYRO_FS_500DPS: 0x01,
    GYRO_FS_1000DPS: 0x02,
    GYRO_FS_2000DPS: 0x03,
}

GYRO_SENSITIVITY_MDPS = {
    GYRO_FS_125DPS: 4.375,
    GYRO_FS_250DPS: 8.75,
    GYRO_FS_500DPS: 17.50,
    GYRO_FS_1000DPS: 35.0,
    GYRO_FS_2000DPS: 70.0,
}

TEMP_SENSITIVITY = 256.0
TEMP_OFFSET = 25.0

STANDARD_GRAVITY = 9.80665
