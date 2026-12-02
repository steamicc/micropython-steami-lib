"""Estimate a 2D position from the RSSI of three BLE beacons (trilateration).

Port of the Arduino BleTrilateration example. Three STeaMi boards run
beacon.py at known positions, with BEACON_NAME set to "Beacon_M1",
"Beacon_M2" and "Beacon_M3". This mobile board scans all three, turns each
RSSI into a distance with the log-distance path loss model, then solves the
position:

    d = 10 ^ ((RSSI_ref - RSSI) / (10 * n))   (in metres)

Beacon coordinates (cm, measured on site, to adapt to your room):

    Beacon_M1 = (  0,   0)
    Beacon_M2 = (420,   0)
    Beacon_M3 = (330, 278)

Calibration (nRF Connect, iPhone 17 Pro Max):

    RSSI_ref at 1 m: M1=-75, M2=-75, M3=-80
    Path loss n:     M1=3.99, M2=4.32, M3=2.66

Every 500 ms the serial console shows the distances and the position; every
2 s it also shows an ASCII map (1 char = 10 cm). A distance above 430 cm is
not trusted ("n/a"), and a position more than 550 cm away from the centre of
the triangle is rejected.

The position is smoothed by an exponential filter (ALPHA = 0.15) and only
moves when the filtered step is at least MIN_MOVE_CM, as in the Arduino
example.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
"""

import asyncio
import math
from time import ticks_diff, ticks_ms

import aioble
import bluetooth

# === Beacon configuration ===
BEACON_NAMES = ("Beacon_M1", "Beacon_M2", "Beacon_M3")

# Beacon positions in cm
BEACON_X = (0.0, 420.0, 330.0)
BEACON_Y = (0.0, 0.0, 278.0)

# Path loss calibration (measured on site)
RSSI_REF = (-75.0, -75.0, -80.0)
PATH_LOSS_N = (3.99, 4.32, 2.66)

# === Trilateration validity ===
MAX_DIST_CM = 430.0
MAX_VALID_CM = 550.0
EPSILON = 1e-6  # below it, the beacons are taken as aligned
CENTROID_X = sum(BEACON_X) / 3
CENTROID_Y = sum(BEACON_Y) / 3

# === RSSI smoothing ===
RSSI_SAMPLES = 8

# === Position filtering ===
ALPHA = 0.15
MIN_MOVE_CM = 15.0

UPDATE_MS = 500
MAP_PERIOD_MS = 2000

# === ASCII map: 42 x 28 chars, 1 char = 10 cm ===
MAP_COLS = 42
MAP_ROWS = 28

# === Scan ===
SCAN_BURST_MS = 1000
SCAN_INTERVAL_US = 30_000
SCAN_WINDOW_US = 30_000  # window = interval: the radio listens all the time

rssi_history = [[] for _ in BEACON_NAMES]
current_rssi = [0] * len(BEACON_NAMES)
beacon_seen = [False] * len(BEACON_NAMES)
filtered = None  # (x, y) in cm, None until the first position


def start_ble():
    """Turn the radio on. False, with a message, when it does not start."""
    try:
        bluetooth.BLE().active(True)
    except OSError as e:
        print("BLE init failed!", e)
        print("Check that the BLE HCI Layer radio stack is installed.")
        return False
    return True


def smooth_rssi(i, rssi):
    """Add a sample of beacon i; its RSSI is the mean of the last RSSI_SAMPLES."""
    history = rssi_history[i]
    history.append(rssi)
    if len(history) > RSSI_SAMPLES:
        history.pop(0)
    current_rssi[i] = int(sum(history) / len(history))  # rounded toward 0 (as C)


def rssi_to_distance(rssi, i):
    """Distance to beacon i in cm, or None when the signal is too weak to trust.

    No clamping to MAX_DIST_CM: a clamped distance would let the solver
    succeed on aberrant inputs and lock the position near the centre.
    """
    d = 10 ** ((RSSI_REF[i] - rssi) / (10 * PATH_LOSS_N[i])) * 100  # m -> cm
    if d > MAX_DIST_CM:
        return None
    return d


def trilaterate(r0, r1, r2):
    """(x, y) in cm from the three distances, or None when rejected."""
    x1, y1 = BEACON_X[0], BEACON_Y[0]
    x2, y2 = BEACON_X[1], BEACON_Y[1]
    x3, y3 = BEACON_X[2], BEACON_Y[2]

    a = 2 * (x2 - x1)
    b = 2 * (y2 - y1)
    c = r0 * r0 - r1 * r1 - x1 * x1 + x2 * x2 - y1 * y1 + y2 * y2
    d = 2 * (x3 - x1)
    e = 2 * (y3 - y1)
    f = r0 * r0 - r2 * r2 - x1 * x1 + x3 * x3 - y1 * y1 + y3 * y3

    denom = a * e - b * d
    if abs(denom) < EPSILON:
        return None

    x = (c * e - f * b) / denom
    y = (a * f - d * c) / denom

    # Reject if too far from the centroid
    if math.sqrt((x - CENTROID_X) ** 2 + (y - CENTROID_Y) ** 2) > MAX_VALID_CM:
        return None
    return x, y


def apply_filter(x, y):
    """Exponential filter; a filtered step under MIN_MOVE_CM is ignored."""
    global filtered
    if filtered is None:
        filtered = (x, y)
        return
    fx = ALPHA * x + (1 - ALPHA) * filtered[0]
    fy = ALPHA * y + (1 - ALPHA) * filtered[1]
    if math.sqrt((fx - filtered[0]) ** 2 + (fy - filtered[1]) ** 2) < MIN_MOVE_CM:
        return
    filtered = (fx, fy)


def map_cell(x, y):
    """(row, column) of a point in cm, kept on the map."""
    col = max(0, min(MAP_COLS - 1, int(x / 10)))
    row = max(0, min(MAP_ROWS - 1, MAP_ROWS - 1 - int(y / 10)))
    return row, col


def print_map():
    grid = [["."] * MAP_COLS for _ in range(MAP_ROWS)]
    for i in range(len(BEACON_NAMES)):
        row, col = map_cell(BEACON_X[i], BEACON_Y[i])
        grid[row][col] = str(i + 1)
    if filtered is not None:
        row, col = map_cell(*filtered)
        grid[row][col] = "X"

    print()
    print("=== Position Map (1 char = 10cm) ===")
    for line in grid:
        print("".join(line))
    print("1=M1  2=M2  3=M3  X=You")


def update():
    """Distances, position and map, as one loop() of the Arduino example."""
    seen = beacon_seen.count(True)
    if seen < 3:
        print("Waiting for beacons ({}/3 seen)...".format(seen))
        return False

    # A beacon too weak to trust gives no position rather than a clamped
    # distance fed to the solver.
    d = [rssi_to_distance(current_rssi[i], i) for i in range(len(BEACON_NAMES))]
    line = "Distances: "
    for name, dist in zip(BEACON_NAMES, d):
        line += "{}={}  ".format(name, "n/a" if dist is None else "{}cm".format(int(dist)))
    print(line)

    if None in d:
        print("At least one beacon signal too weak — skipping trilateration.")
        return False

    position = trilaterate(d[0], d[1], d[2])
    if position is None:
        print("Trilateration failed — aberrant result rejected.")
        return False

    apply_filter(*position)
    print("Position: X={}cm  Y={}cm".format(int(filtered[0]), int(filtered[1])))
    return True


async def scan_task():
    while True:
        async with aioble.scan(
            SCAN_BURST_MS, interval_us=SCAN_INTERVAL_US, window_us=SCAN_WINDOW_US
        ) as scanner:
            async for result in scanner:
                name = result.name()
                if name in BEACON_NAMES:
                    i = BEACON_NAMES.index(name)
                    smooth_rssi(i, result.rssi)
                    beacon_seen[i] = True


async def update_task():
    last_map = ticks_ms()
    while True:
        await asyncio.sleep_ms(UPDATE_MS)
        # The map is printed every 2 s, after a valid position only.
        if update() and ticks_diff(ticks_ms(), last_map) > MAP_PERIOD_MS:
            last_map = ticks_ms()
            print_map()


async def main():
    await asyncio.gather(scan_task(), update_task())


print("BLE Trilateration Indoor Positioning")
print("Beacon layout (cm):")
for name, x, y in zip(BEACON_NAMES, BEACON_X, BEACON_Y):
    print("  {} = ({}, {})".format(name, int(x), int(y)))
print()

if not start_ble():
    raise SystemExit

print("Scanning...")
asyncio.run(main())
