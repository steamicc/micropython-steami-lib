from micropython import const

# Lipo Battery Capacity
LIPO_BATTERY_CAPACITY = const(650)  # 650 mAh

BQ27441_I2C_ADDRESS = const(0x55)  # Default I2C address of the BQ27441-G1A

# General Constants #
BQ27441_DEVICE_ID = const(0x0421)  # Default device ID

# Control Sub-commands #

# Issuing a Control() command requires a subsequent 2-byte subcommand. These
# additional bytes specify the particular control function desired. The
# Control() command allows the system to control specific features of the fuel
# gauge during normal operation and additional features when the device is in
# different access modes.

BQ27441_CONTROL_DEVICE_TYPE = const(0x01)
BQ27441_CONTROL_SET_CFGUPDATE = const(0x13)
