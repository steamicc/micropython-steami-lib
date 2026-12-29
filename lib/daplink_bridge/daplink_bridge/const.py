from micropython import const

# I2C address (7-bit) — 0x76 in 8-bit (CODAL convention)
DAPLINK_BRIDGE_DEFAULT_ADDR = const(0x3B)

# WHO_AM_I expected value
DAPLINK_BRIDGE_WHO_AM_I_VAL = const(0x4C)

# Commands — bridge level
CMD_WHO_AM_I = const(0x01)
CMD_GET_VERSION = const(0x02)
CMD_READ_SECTOR = const(0x20)
CMD_WRITE_CONFIG = const(0x30)
CMD_READ_CONFIG = const(0x31)
CMD_CLEAR_CONFIG = const(0x32)

# Registers
REG_STATUS = const(0x80)
REG_ERROR = const(0x81)

# Status register bits
STATUS_BUSY = const(0x80)
# Set by the firmwares that answer CMD_GET_VERSION (older ones leave it at 0)
STATUS_VERSION = const(0x01)

# Error register bits
ERROR_BAD_PARAM = const(0x01)
ERROR_CMD_FAILED = const(0x80)

# Protocol limits
MAX_WRITE_CHUNK = const(30)
SECTOR_SIZE = const(256)
CONFIG_SIZE = const(1024)

# CMD_GET_VERSION answer: b"STM1", then release and date (uint32 little-endian)
VERSION_MARK = b"STM1"
VERSION_SIZE = const(12)

# Config zone probe timings (ms)
PROBE_TIMEOUT_MS = const(500)
PROBE_SETTLE_MS = const(150)

# Reads of ERROR that follow a config command, which runs in one step
# (see DaplinkBridge._command_error)
CONFIG_ERROR_READS = const(3)
