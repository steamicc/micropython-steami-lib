"""Scan for a named BLE beacon and print a proximity gauge from its RSSI.

Port of the Arduino BleRssiProximity example. One STeaMi runs beacon.py
(broadcaster, named "STeaMi-Beacon"). This STeaMi scans, keeps the
advertisements of BEACON_NAME, averages the last 5 RSSI values and prints a
0-100 % ASCII gauge on the serial console:

    RSSI: -58 dBm | [=========>          ] 53%

-30 dBm (very close) gives 100 %, -90 dBm (far away) gives 0 %.

The scan runs in bursts of SCAN_BURST_MS, one after the other: aioble keeps
an entry for every device seen during a scan, and a new burst forgets them,
so a room full of phones does not fill the RAM.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
"""

import asyncio

import aioble
import bluetooth

# === Configuration ===
BEACON_NAME = "STeaMi-Beacon"
RSSI_NEAR = -30  # dBm, very close
RSSI_FAR = -90  # dBm, far away
RSSI_SAMPLES = 5  # moving average window

# === Scan ===
SCAN_BURST_MS = 1000
SCAN_INTERVAL_US = 30_000
SCAN_WINDOW_US = 30_000  # window = interval: the radio listens all the time

GAUGE_WIDTH = 20

rssi_history = []


def start_ble():
    """Turn the radio on. False, with a message, when it does not start."""
    try:
        bluetooth.BLE().active(True)
    except OSError as e:
        print("BLE init failed!", e)
        print("Check that the BLE HCI Layer radio stack is installed.")
        return False
    return True


def smooth_rssi(rssi):
    """Add a sample; the mean of the last RSSI_SAMPLES, rounded toward 0 (as C)."""
    rssi_history.append(rssi)
    if len(rssi_history) > RSSI_SAMPLES:
        rssi_history.pop(0)
    return int(sum(rssi_history) / len(rssi_history))


def rssi_to_proximity(rssi):
    """0 % at RSSI_FAR or below, 100 % at RSSI_NEAR or above."""
    if rssi >= RSSI_NEAR:
        return 100
    if rssi <= RSSI_FAR:
        return 0
    return int((rssi - RSSI_FAR) / (RSSI_NEAR - RSSI_FAR) * 100)


def gauge(proximity):
    """ASCII gauge such as [=========>          ]."""
    filled = proximity * GAUGE_WIDTH // 100
    if filled == 0:
        return "[" + " " * GAUGE_WIDTH + "]"
    return "[" + "=" * (filled - 1) + ">" + " " * (GAUGE_WIDTH - filled) + "]"


async def main():
    print("Scanning...")
    while True:
        async with aioble.scan(
            SCAN_BURST_MS, interval_us=SCAN_INTERVAL_US, window_us=SCAN_WINDOW_US
        ) as scanner:
            async for result in scanner:
                if result.name() == BEACON_NAME:
                    rssi = smooth_rssi(result.rssi)
                    proximity = rssi_to_proximity(rssi)
                    print("RSSI: {} dBm | {} {}%".format(rssi, gauge(proximity), proximity))


print("BLE RSSI Proximity Scanner")
print("Looking for:", BEACON_NAME)

if not start_ble():
    raise SystemExit

asyncio.run(main())
