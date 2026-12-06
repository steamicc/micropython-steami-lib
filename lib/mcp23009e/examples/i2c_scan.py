"""
I2C scan of the two STeaMi buses, to find the MCP23009E and the other chips
that answer.

The script first resets the expander (RST_EXPANDER held low for one second),
then scans every 7-bit address from 0x08 to 0x77 on:
  - the internal bus, I2C("I2CINT") (SDA PB9, SCL PB8), where the MCP23009E
    and the other on-board chips sit;
  - the external bus, I2C("I2CEXT") (SDA PC1, SCL PC0), the I2C pins of the edge
    connector.
Each address that answers is printed in hexadecimal and decimal. 0x20,
MCP23009_I2C_ADDR, is marked as the MCP23009E default address, and the rest
of 0x20-0x27 as a possible MCP23xxx.
"""

from time import sleep

from machine import I2C, Pin
from mcp23009e.const import MCP23009_I2C_ADDR

# Hold the expander in reset for one second, then release it.
reset = Pin("RST_EXPANDER")
reset.init(Pin.OUT)
reset.value(0)
sleep(1)
reset.value(1)


print("=" * 60)
print("I2C scanner - looking for devices")
print("=" * 60)
print()

# (name, bus name, pins) of the two board buses
buses = [
    ("internal", "I2CINT", "SDA=PB9 SCL=PB8"),
    ("external", "I2CEXT", "SDA=PC1 SCL=PC0"),
]

for name, bus_id, pins in buses:
    try:
        print(f"Scanning the {name} I2C bus...")
        i2c = I2C(bus_id)

        print(f"  Configuration: {pins}")

        # Scan every address from 0x08 to 0x77
        devices = i2c.scan()

        if devices:
            print(f"  ✓ {len(devices)} device(s) found:")
            for addr in devices:
                print(f"    - 0x{addr:02X} (decimal: {addr})")

                if addr == MCP23009_I2C_ADDR:
                    print("      → Could be the MCP23009E (default address)")
                elif addr in range(0x20, 0x28):
                    print("      → Could be an MCP23xxx")
        else:
            print(f"  ✗ No device found on the {name} bus")

        print()

    except Exception as e:
        print(f"  ✗ Error while scanning the {name} bus: {e}")
        print()

print("=" * 60)
print("Scan complete!")
print()
print("Notes:")
print("  - The MCP23009E default address is 0x20 (decimal 32)")
print("  - Standard MCP23xxx chips use 0x20-0x27")
print("  - Check your board schematic to confirm the address")
print("=" * 60)
