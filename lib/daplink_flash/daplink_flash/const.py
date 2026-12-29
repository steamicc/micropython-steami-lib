from micropython import const

# Commands — flash level
CMD_READ_SECTOR = const(0x20)

# Protocol limits
MAX_WRITE_CHUNK = const(30)
SECTOR_SIZE = const(256)
# The file area: the last 4 KB of the 8 MB hold the filename
MAX_SECTORS = const(32752)
FILENAME_LEN = const(8)
EXT_LEN = const(3)
