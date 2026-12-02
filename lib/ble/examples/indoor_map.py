"""Real-time indoor position on an ASCII map, by BLE trilateration.

Port of the Arduino BleIndoorMap example, with the same classroom activity
sheet (indoor_map.md, next to this file). Three STeaMi boards run beacon.py
at known positions, with BEACON_NAME set to "Beacon_M1", "Beacon_M2" and
"Beacon_M3". This board scans them, turns each RSSI into a distance, solves
its position and redraws, every 500 ms, a map of the room (1 char = 10 cm)
with the beacons (1, 2, 3), the position (X) and its last 5 places (.), then
the state of each beacon. A beacon not heard for 5 s is shown NOT SEEN and
no position is computed until it comes back.

The map is redrawn in place with ANSI escape codes: use a terminal that
understands them (mpremote, screen, PuTTY...).

Commands, on the buttons or as keys on the serial console:

    A     or c: clear the trail and reset the position
    MENU  or h: print the help and the beacon layout

The keys are the ones of the Arduino example. They reach the board only when
the console passes them (mpremote repl with this file copied as main.py, for
example); mpremote run does not: use the buttons.

Same model, coordinates and calibration as trilateration.py: edit BEACON_X,
BEACON_Y, RSSI_REF and PATH_LOSS_N for your room.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
"""

import asyncio
import math
import select
import sys
from time import ticks_diff, ticks_ms

import aioble
import bluetooth
from steami import Buttons

# === Beacon configuration ===
BEACON_NAMES = ("Beacon_M1", "Beacon_M2", "Beacon_M3")

BEACON_X = (0.0, 420.0, 330.0)
BEACON_Y = (0.0, 0.0, 278.0)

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
BEACON_TIMEOUT_MS = 5000

# === Position filtering ===
ALPHA = 0.15
MIN_MOVE_CM = 15.0

# === Position trail ===
TRAIL_LEN = 5

# === ASCII map dimensions ===
MAP_COLS = 44
MAP_ROWS = 30
CM_PER_COL = 10.0
CM_PER_ROW = 10.0

UPDATE_MS = 500

# === Scan ===
SCAN_BURST_MS = 1000
SCAN_INTERVAL_US = 30_000
SCAN_WINDOW_US = 30_000  # window = interval: the radio listens all the time

# Button -> serial command.
BUTTON_COMMANDS = (("A", "c"), ("MENU", "h"))

rssi_history = [[] for _ in BEACON_NAMES]
current_rssi = [0] * len(BEACON_NAMES)
beacon_seen = [False] * len(BEACON_NAMES)
last_seen_ms = [0] * len(BEACON_NAMES)

filtered = None  # (x, y) in cm, None until the first position
trail = []  # the last TRAIL_LEN positions, oldest first

buttons = Buttons()

# Keys typed on the serial console.
keys = select.poll()
keys.register(sys.stdin, select.POLLIN)


def read_command():
    """The next command, from the serial console or the buttons, or None."""
    if keys.poll(0):
        return sys.stdin.read(1)
    for button, command in BUTTON_COMMANDS:
        if buttons.was_pressed(button):
            return command
    return None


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
    """Distance to beacon i in cm, or None when the signal is too weak to trust."""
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

    if math.sqrt((x - CENTROID_X) ** 2 + (y - CENTROID_Y) ** 2) > MAX_VALID_CM:
        return None
    return x, y


def apply_filter(x, y):
    """Exponential filter; a filtered step under MIN_MOVE_CM is ignored.

    The position left behind goes to the trail.
    """
    global filtered
    if filtered is None:
        filtered = (x, y)
        return
    fx = ALPHA * x + (1 - ALPHA) * filtered[0]
    fy = ALPHA * y + (1 - ALPHA) * filtered[1]
    if math.sqrt((fx - filtered[0]) ** 2 + (fy - filtered[1]) ** 2) < MIN_MOVE_CM:
        return
    trail.append(filtered)
    if len(trail) > TRAIL_LEN:
        trail.pop(0)
    filtered = (fx, fy)


def clear_trail():
    global filtered
    trail.clear()
    filtered = None
    print("Trail cleared.")


def expire_beacons():
    """Forget the beacons not heard for BEACON_TIMEOUT_MS; how many are left."""
    now = ticks_ms()
    for i in range(len(BEACON_NAMES)):
        if beacon_seen[i] and ticks_diff(now, last_seen_ms[i]) > BEACON_TIMEOUT_MS:
            beacon_seen[i] = False
    return beacon_seen.count(True)


def print_beacon_status():
    expire_beacons()
    now = ticks_ms()
    print("--- Beacons ---")
    for i, name in enumerate(BEACON_NAMES):
        if beacon_seen[i]:
            dist = rssi_to_distance(current_rssi[i], i)
            print(
                "  {}: OK  RSSI={}dBm  dist={}  age={}s".format(
                    name,
                    current_rssi[i],
                    "n/a" if dist is None else "{}cm".format(int(dist)),
                    ticks_diff(now, last_seen_ms[i]) // 1000,
                )
            )
        else:
            print("  {}: NOT SEEN".format(name))


def map_cell(x, y):
    """(row, column) of a point in cm, kept inside the border."""
    col = max(1, min(MAP_COLS - 2, 1 + int(x / CM_PER_COL)))
    row = max(1, min(MAP_ROWS - 2, MAP_ROWS - 2 - int(y / CM_PER_ROW)))
    return row, col


def print_map():
    grid = [["|"] + [" "] * (MAP_COLS - 2) + ["|"] for _ in range(MAP_ROWS)]
    grid[0] = grid[MAP_ROWS - 1] = ["+"] + ["-"] * (MAP_COLS - 2) + ["+"]

    for i in range(len(BEACON_NAMES)):
        row, col = map_cell(BEACON_X[i], BEACON_Y[i])
        grid[row][col] = str(i + 1)
    for x, y in trail:
        row, col = map_cell(x, y)
        if grid[row][col] == " ":
            grid[row][col] = "."
    if filtered is not None:
        row, col = map_cell(*filtered)
        grid[row][col] = "X"

    print("\033[2J\033[H", end="")  # clear the terminal, cursor home
    print("+------ BLE Indoor Map ------+")
    for line in grid:
        print("".join(line))
    print("1=M1  2=M2  3=M3  X=You  .=trail")

    if filtered is not None:
        print("Position: X={}cm  Y={}cm".format(int(filtered[0]), int(filtered[1])))
    else:
        print("Position: waiting for all 3 beacons...")

    print_beacon_status()
    print("Commands: c=clear trail  h=help  (buttons: A=clear  MENU=help)")


def print_help():
    print("=== BLE Indoor Map ===")
    print("c (or A) → clear trail and reset position")
    print("h (or MENU) → help")
    print("Beacon layout (cm):")
    for i in range(len(BEACON_NAMES)):
        print("  M{} = ({}, {})".format(i + 1, int(BEACON_X[i]), int(BEACON_Y[i])))


def update():
    """Expire the beacons, then compute the position when all 3 are heard."""
    if expire_beacons() < 3:
        return
    d = [rssi_to_distance(current_rssi[i], i) for i in range(len(BEACON_NAMES))]
    if None in d:
        return
    position = trilaterate(d[0], d[1], d[2])
    if position is not None:
        apply_filter(*position)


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
                    last_seen_ms[i] = ticks_ms()


async def display_task():
    last_update = ticks_ms()
    while True:
        command = read_command()
        if command == "c":
            clear_trail()
        elif command == "h":
            print_help()

        if ticks_diff(ticks_ms(), last_update) >= UPDATE_MS:
            last_update = ticks_ms()
            update()
            print_map()
        await asyncio.sleep_ms(50)


async def main():
    await asyncio.gather(scan_task(), display_task())


print_help()

if not start_ble():
    raise SystemExit

buttons.begin()  # A and MENU work even when the D-pad does not answer
print("Scanning for beacons...")
asyncio.run(main())
