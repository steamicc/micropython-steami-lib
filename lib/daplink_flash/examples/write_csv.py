"""Write CSV data to flash via DAPLink bridge."""

from time import sleep_ms

from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C

# Wait longer than the 500 ms the DAPLink chip may take to answer (in us):
# a read given up earlier can block the bus.
i2c = I2C("I2CINT", timeout=600_000)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

print("WHO_AM_I:", hex(bridge.device_id()))

# Set filename and erase
flash.set_filename("DATA", "CSV")
flash.clear_flash()
sleep_ms(500)
print("Flash erased.")

# Write CSV header + data
flash.write_line("temperature;humidity;pressure")
flash.write_line("25.3;48.2;1013.5")
flash.write_line("25.5;47.8;1013.4")
flash.write_line("25.4;48.0;1013.6")
print("Data written.")

# Read back
content = flash.read()
print("File content:")
print(content.decode())
