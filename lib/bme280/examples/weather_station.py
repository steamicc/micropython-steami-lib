"""Continuous weather monitoring with altitude estimation.

Reads temperature, pressure, and humidity every 5 seconds in normal mode,
computes altitude using the driver's built-in barometric formula,
and logs each measurement to the DAPLink flash as CSV.
"""

from time import sleep

from bme280 import BME280
from bme280.const import FILTER_16, OSRS_X2, OSRS_X16, STANDBY_1000_MS
from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash
from machine import I2C

i2c = I2C("I2CINT")

sensor = BME280(i2c)
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

# Adjust sea-level pressure to local conditions for accurate altitude
# sensor.sea_level_pressure_hpa = 1020.0

# Configure for weather monitoring: high pressure resolution, moderate temp/hum
sensor.set_oversampling(temperature=OSRS_X2, pressure=OSRS_X16, humidity=OSRS_X2)
sensor.set_iir_filter(FILTER_16)
sensor.set_continuous(standby=STANDBY_1000_MS)

# Prepare flash logging
flash.set_filename("WEATHER", "CSV")

# The file is never erased here: a new run appends to it. To start over,
# call flash.clear_flash() once, then read_sector(0) to wait for the end.
# The CSV header is written only when the file is empty (its first byte is
# 0xFF; read_sector() returns raw bytes).
try:
    file_empty = flash.read_sector(0)[0] == 0xFF
except OSError:
    file_empty = True
if file_empty:
    flash.write_line("temperature;pressure;humidity;altitude")

while True:
    temperature, pressure, humidity = sensor.read()
    alt = sensor.altitude(pressure_hpa=pressure)

    print(
        "T: {:.1f} C  P: {:.1f} hPa  H: {:.1f} %RH  Alt: {:.0f} m".format(
            temperature, pressure, humidity, alt
        )
    )
    flash.write_line(
        "{:.1f};{:.1f};{:.1f};{:.0f}".format(temperature, pressure, humidity, alt)
    )

    sleep(5)
