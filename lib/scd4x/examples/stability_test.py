"""One-hour stability test: a CSV line every 30 seconds.

First test of a new sensor on the bench. Leave the board still, in a room
without people if possible, and keep the serial output:

    mpremote mount lib/scd4x run lib/scd4x/examples/stability_test.py > scd4x.csv

Each line gives the last measurement and the extreme CO2 values of the last
30 seconds. "samples" counts the measurements received (6 are expected, 5 or 7
now and then), "errors" the failed transfers since the start: only the first
one of each line is printed. No sample and no new error: the sensor has lost
its supply. The lines starting with "#" are not data. Nothing is saved in the
sensor.
"""

from time import sleep_ms, ticks_add, ticks_diff, ticks_ms

from machine import I2C
from scd4x import SCD4X

DURATION_S = 3600
LINE_PERIOD_S = 30

i2c = I2C("I2CEXT")
sensor = SCD4X(i2c)

print("# variant: {} (0: SCD40, 1: SCD41, 5: SCD43)".format(sensor.device_id()))
print("# serial number: {:012X}".format(sensor.serial_number()))
print("# self-heating offset: {:.2f} C".format(sensor.self_heating_offset()))
print("# altitude: {} m".format(sensor.altitude_m()))
print("# automatic self-calibration: {}".format(sensor.auto_calibration()))
print("elapsed_s,co2_ppm,co2_min,co2_max,temperature_c,humidity_rh,samples,errors")

sensor.set_continuous()
next_line = ticks_ms()
errors = 0
lowest = None
highest = None

try:
    for elapsed_s in range(LINE_PERIOD_S, DURATION_S + 1, LINE_PERIOD_S):
        next_line = ticks_add(next_line, LINE_PERIOD_S * 1000)
        samples = []
        reported = False
        while ticks_diff(next_line, ticks_ms()) > 0:
            try:
                if sensor.data_ready():
                    samples.append(sensor.read())
            except OSError as exc:
                errors += 1
                if not reported:
                    print("# {}: {}".format(type(exc).__name__, exc))
                    reported = True
            sleep_ms(200)

        if samples:
            co2, temperature, humidity = samples[-1]
            values = [sample[0] for sample in samples]
            low, high = min(values), max(values)
            lowest = low if lowest is None else min(lowest, low)
            highest = high if highest is None else max(highest, high)
            line = "{},{},{},{},{:.2f},{:.2f}".format(
                elapsed_s, co2, low, high, temperature, humidity
            )
        else:
            line = "{},,,,,".format(elapsed_s)
        print("{},{},{}".format(line, len(samples), errors))
finally:
    try:
        sensor.stop_continuous()
    except OSError as exc:
        print("# not stopped: {}: {}".format(type(exc).__name__, exc))

print("# end: CO2 from {} to {} ppm, {} errors".format(lowest, highest, errors))
