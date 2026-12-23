"""Advertise a counter over BLE and print the STeaMi boards heard nearby.

Works on every release (V1a, V1b and V1c) with the BLE HCI Layer wireless
stack installed. Run it on two boards or more: each one advertises its name
(STeaMi- and the end of its address) and a counter that goes up every
second, and prints the boards it hears, strongest signal first, with their
counter and signal strength. Press Ctrl-C to stop.

The frame is the one of the BLE scenarios (name, then an int16 in the
manufacturer data): the Arduino sketches and the scenarios hear it too.
Advertising and listening alternate inside Radio (0.2 to 0.7 s per cycle),
so a counter can arrive a second late.
"""

from time import sleep_ms

from steami import Radio

radio = Radio()
if not radio.begin():
    print("No radio:", radio.error())
    raise SystemExit

print("This board:", radio.name())
radio.listen()

counter = 0
try:
    while True:
        radio.advertise(value=counter)
        boards = radio.devices("STeaMi")
        print("Sent", counter, "- heard", len(boards), "board(s)")
        for name in boards:
            print("  ", name, radio.value(name), radio.rssi(name), "dBm")
        counter = (counter + 1) % 32768
        sleep_ms(1000)
except KeyboardInterrupt:
    pass
finally:
    radio.end()
