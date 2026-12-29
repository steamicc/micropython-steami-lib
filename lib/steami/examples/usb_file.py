"""Append the temperature to a CSV file of the STeaMi USB drive every 10 s.

WARNING: this script writes to the flash of the DAPLink chip (the file of the
STeaMi USB drive): it names the file TEMP.CSV, and erases it when button A is
held at start-up.

Works on every release (V1a, V1b and V1c). The DAPLink chip keeps one file,
shared with the other logging scripts: the lines are appended after what it
holds. Hold button A while the script starts to erase it and begin with the
CSV header. Unplug the USB cable and the battery, then plug the board back in,
to see TEMP.CSV on the USB drive and open it in a spreadsheet. Writing takes
about 6 ms per byte.
"""

from time import sleep_ms, ticks_diff, ticks_ms

from steami import Buttons, Temperature, UsbFile

PERIOD_MS = 10000

usb_file = UsbFile()
if not usb_file.begin():
    print("No USB file:", usb_file.error())
    raise SystemExit

usb_file.set_name("TEMP", "CSV")
if Buttons().is_pressed("A"):
    print("Button A held: erasing the file (up to about 20 s).")
    if usb_file.clear():
        usb_file.write_line("seconds,temperature_c")
    else:
        print("Erase failed: the file keeps its content.")

temperature = Temperature()
start_ms = ticks_ms()
while True:
    seconds = ticks_diff(ticks_ms(), start_ms) // 1000
    line = "{},{:.2f}".format(seconds, temperature.read())
    if usb_file.write_line(line):
        print(line)
    else:
        print("Write failed (flash full?).")
    sleep_ms(PERIOD_MS)
