"""Loop that reads pressure + temperature every 5s, prints a formatted summary, and appends each measurement to a CSV file on the DAPLink flash using daplink_flash (set_filename, write_line). The file can then be read back from USB mass storage."""

from time import sleep

from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C
from wsen_pads import WSEN_PADS
from wsen_pads.const import ODR_10_HZ

i2c = I2C("I2CINT")

sensor = WSEN_PADS(i2c)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

sensor.set_continuous(odr=ODR_10_HZ)

# Set filename
flash.set_filename("WSTATION", "CSV")

# The file is never erased here: a new run appends to it. To start over,
# call flash.clear_flash() once, then read_sector(0) to wait for the end.
# The CSV header is written only when the file is empty (its first byte is
# 0xFF; read_sector() returns raw bytes).
try:
    file_empty = flash.read_sector(0)[0] == 0xFF
except OSError:
    file_empty = True
if file_empty:
    flash.write_line("temperature;pressure")

while True:
    pressure = sensor.pressure_hpa()
    temperature = sensor.temperature()

    print("P:", pressure, "hPa  T:", temperature, "°C")
    flash.write_line("{:.1f};{:.1f}".format(temperature, pressure))

    sleep(5)
