"""CFGUPMODE flag of a fake BQ27441 fuel gauge.

On the gauge, the CFGUPMODE bit of Flags() (0x06) follows the Control()
(0x00) subcommands: SET_CFGUPDATE raises it once the gauge is in CONFIG
UPDATE, SOFT_RESET, EXIT_CFGUPDATE and EXIT_RESIM clear it on the way out.
A fixed FLAGS value cannot test both enter_config() and exit_config().
"""

CONTROL = 0x00
FLAGS = 0x06
CFGUPMODE = 0x10

_SET_CFGUPDATE = 0x13
_LEAVE_CFGUPDATE = (0x42, 0x43, 0x44)  # SOFT_RESET, EXIT_CFGUPDATE, EXIT_RESIM


def flags_after_write(flags, reg, buf, enters=True):
    """Return the FLAGS low byte after writing `buf` to `reg`, or None.

    None means the write leaves FLAGS unchanged. With `enters=False`, the
    gauge never enters CONFIG UPDATE (sealed, busy).
    """
    if reg != CONTROL or len(buf) != 2 or buf[1] != 0x00:
        return None
    if buf[0] == _SET_CFGUPDATE:
        return flags | CFGUPMODE if enters else None
    if buf[0] in _LEAVE_CFGUPDATE:
        return flags & ~CFGUPMODE
    return None


def attach(i2c, address):
    """Make a FakeI2C follow the CFGUPMODE flag of a gauge at `address`.

    Set `i2c.cfgupmode_rises = False` for a gauge that never enters
    CONFIG UPDATE.
    """
    raw_write = i2c.writeto_mem
    i2c.cfgupmode_rises = True

    def write(addr, reg, buf, *, addrsize=8):
        raw_write(addr, reg, buf, addrsize=addrsize)
        if addr != address:
            return
        flags = i2c._registers.get(FLAGS, b"\x00\x00")
        new = flags_after_write(flags[0], reg, bytes(buf), i2c.cfgupmode_rises)
        if new is not None:
            i2c._registers[FLAGS] = bytes([new]) + flags[1:2]

    i2c.writeto_mem = write
