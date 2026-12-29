from micropython import const

# I2C address (7-bit) — 0x76 in 8-bit (CODAL convention)
DAPLINK_BRIDGE_DEFAULT_ADDR = const(0x3B)

# WHO_AM_I expected value
DAPLINK_BRIDGE_WHO_AM_I_VAL = const(0x4C)

# Commands — bridge level
CMD_GET_VERSION = const(0x02)
CMD_READ_SECTOR = const(0x20)

# Registers
REG_STATUS = const(0x80)

# Status register bits
# Set by the firmwares that answer CMD_GET_VERSION (older ones leave it at 0)
STATUS_VERSION = const(0x01)

# Error register bits
ERROR_BAD_PARAM = const(0x01)
ERROR_CMD_FAILED = const(0x80)

# Protocol limits
MAX_WRITE_CHUNK = const(30)
SECTOR_SIZE = const(256)
CONFIG_SIZE = const(1024)

# Start of the CMD_GET_VERSION answer
VERSION_MARK = b"STM1"
