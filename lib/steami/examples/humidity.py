"""Print the relative humidity and the dew point once per second.

Works on every release: the BME280 on a V1c, the WSEN-HIDS on a V1a or V1b.
chip() tells which one answered. The dew point is the temperature at which the
water vapour of the air would condense: dew_point() computes it from the
humidity and the board temperature (Magnus formula).

If no sensor answers, begin() returns False and error() says why; the library
also prints one message with its code.
"""

import math
from time import sleep

from steami import Humidity

humidity = Humidity()

if humidity.begin():
    print("Humidity sensor:", humidity.chip())
else:
    print("No humidity sensor:", humidity.error())

while True:
    percent = humidity.read()
    if not math.isnan(percent):
        dew_point = humidity.dew_point()
        if math.isnan(dew_point):
            print("{:.1f} %RH".format(percent))
        else:
            print("{:.1f} %RH, dew point {:.1f} C".format(percent, dew_point))
    sleep(1)
