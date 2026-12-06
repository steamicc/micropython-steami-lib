"""Advertise the board name and a live temperature reading over BLE.

Port of the Arduino BleBeacon example, with the same advertisement:

- Complete Local Name: BEACON_NAME, "STeaMi-Beacon" by default;
- Manufacturer Specific Data: company ID 0x0059, then the temperature in
  hundredths of a degree as an int16, most significant byte first.

The advertisement goes out every 100 ms and its temperature is updated once
per second. It is not connectable. Any BLE scanner app (nRF Connect,
LightBlue...) shows it.

One beacon serves several examples of this folder:

- rssi_proximity.py looks for "STeaMi-Beacon", the default name;
- the room examples of micropython-steami-sample (ble-room-mapper and
  ble-trilateration) look for three beacons named "Beacon_M1", "Beacon_M2" and
  "Beacon_M3": set BEACON_NAME to one of these names on each of the three
  beacon boards.

The temperature comes from steami.Temperature, so the same file runs on every
release: the BME280 on a V1c, the WSEN-HIDS (then the WSEN-PADS) on a V1a or
V1b. If no sensor answers, the beacon still advertises its name, without the
manufacturer data, so it can still be used for the RSSI examples.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
Without it the radio does not start and the program stops with a message.

To keep a beacon running away from the computer, copy this file as main.py
on the board.
"""

import asyncio
import math
import struct

import aioble
import bluetooth
from steami import Temperature

# Name to advertise: "STeaMi-Beacon", or "Beacon_M1" to "Beacon_M3" for the
# room mapping examples.
BEACON_NAME = "STeaMi-Beacon"

# Company ID of the manufacturer data, as in the Arduino BleBeacon example.
COMPANY_ID = 0x0059

ADV_INTERVAL_US = 100_000  # one advertisement every 100 ms
UPDATE_MS = 1000  # new temperature every second


def start_ble():
    """Turn the radio on. False, with a message, when it does not start."""
    try:
        bluetooth.BLE().active(True)
    except OSError as e:
        print("BLE init failed!", e)
        print("Check that the BLE HCI Layer radio stack is installed.")
        return False
    return True


async def main():
    print("BLE Beacon ready, advertising as", BEACON_NAME)
    while True:
        celsius = temperature.read()
        manufacturer = None
        if math.isnan(celsius):
            print("Advertising — no temperature")
        else:
            # int16 x100, most significant byte first (as BleBeacon).
            manufacturer = (COMPANY_ID, struct.pack(">h", int(celsius * 100)))
            print("Advertising — T = {:.2f} C".format(celsius))
        try:
            # Advertise for UPDATE_MS, then stop: a non-connectable
            # advertisement always ends with a timeout.
            await aioble.advertise(
                ADV_INTERVAL_US,
                name=BEACON_NAME,
                manufacturer=manufacturer,
                connectable=False,
                timeout_ms=UPDATE_MS,
            )
        except asyncio.TimeoutError:
            pass  # time to read the temperature again


temperature = Temperature()
if temperature.begin():
    print("Temperature sensor:", temperature.chip())
else:
    print("No temperature sensor:", temperature.error())
    print("The beacon advertises its name only.")

if not start_ble():
    raise SystemExit

asyncio.run(main())
