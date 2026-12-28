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


def follow(registers, reg, buf, enters=True):
    """Update the registers of the gauge after writing `buf` to `reg`.

    Over 100 kHz, the gauge takes a subcommand in two writes of one byte, and
    runs it at the second one. With `enters=False`, the gauge never enters
    CONFIG UPDATE (sealed, busy).
    """
    if reg == CONTROL:
        assert len(buf) == 1, "over 100 kHz, the gauge only takes writes of one byte"
        registers[CONTROL] = bytes([buf[0], 0x00])
        return
    if reg != CONTROL + 1:
        return
    low = registers[CONTROL][0]
    registers[CONTROL] = bytes([low, buf[0]])
    if buf[0] != 0x00:
        return
    flags = registers.get(FLAGS, b"\x00\x00")
    if low == _SET_CFGUPDATE and enters:
        registers[FLAGS] = bytes([flags[0] | CFGUPMODE]) + flags[1:2]
    elif low in _LEAVE_CFGUPDATE:
        registers[FLAGS] = bytes([flags[0] & ~CFGUPMODE]) + flags[1:2]


def attach(i2c, address):
    """Make a FakeI2C follow the CFGUPMODE flag of a gauge at `address`.

    Set `i2c.cfgupmode_rises = False` for a gauge that never enters
    CONFIG UPDATE.
    """
    raw_write = i2c.writeto_mem
    i2c.cfgupmode_rises = True

    def write(addr, reg, buf, *, addrsize=8):
        raw_write(addr, reg, buf, addrsize=addrsize)
        if addr == address:
            follow(i2c._registers, reg, bytes(buf), i2c.cfgupmode_rises)

    i2c.writeto_mem = write
