from micropython import const

# Commands — flash level
CMD_SET_FILENAME = const(0x03)
CMD_GET_FILENAME = const(0x04)
CMD_CLEAR_FLASH = const(0x10)
CMD_WRITE_DATA = const(0x11)
CMD_READ_SECTOR = const(0x20)

# Protocol limits
MAX_WRITE_CHUNK = const(30)
SECTOR_SIZE = const(256)
# The file area: the last 4 KB of the 8 MB hold the filename
MAX_SECTORS = const(32752)
FILENAME_LEN = const(8)
EXT_LEN = const(3)

# Reads of ERROR that follow a WRITE_DATA: its third step can still fail, when
# the data crosses a page of the flash (see DaplinkBridge._command_error)
WRITE_ERROR_READS = const(5)
