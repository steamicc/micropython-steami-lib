"""Record the RSSI of BLE beacons at different positions in a room.

Port of the Arduino BleRssiMapper example. Place 2 or 3 STeaMi boards running
beacon.py at known positions, with BEACON_NAME set to "Beacon_M1",
"Beacon_M2" and "Beacon_M3". Walk around the room with this board and record
the RSSI of every visible beacon at each point. At the end, the measurements
are printed as CSV, to copy and save as rssi_map.csv:

    point_id,beacon_name,rssi
    1,Beacon_M1,-63
    1,Beacon_M2,-71

Commands, on the buttons or as keys on the serial console:

    A     or r: record the current RSSI of all visible beacons
    B     or s: stop and print the full CSV
    MENU  or h: print the help

The keys are the ones of the Arduino example. They reach the board only when
the console passes them (Thonny, or mpremote repl with this file copied as
main.py); mpremote run does not: use the buttons.

The RSSI of each beacon is the mean of its last 5 values, and the status line
of the current point is printed every 2 s. The CSV stays in RAM: up to 50
points.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
"""

import asyncio
import select
import sys
from time import ticks_diff, ticks_ms

import aioble
import bluetooth
from steami import Buttons

# === Configuration ===
BEACON_NAMES = ("Beacon_M1", "Beacon_M2", "Beacon_M3")
RSSI_SAMPLES = 5
MAX_POINTS = 50  # max measurement points
MAX_ROWS = MAX_POINTS * len(BEACON_NAMES)
STATUS_PERIOD_MS = 2000

# === Scan ===
SCAN_BURST_MS = 1000
SCAN_INTERVAL_US = 30_000
SCAN_WINDOW_US = 30_000  # window = interval: the radio listens all the time

# Button -> serial command.
BUTTON_COMMANDS = (("A", "r"), ("B", "s"), ("MENU", "h"))

# === RSSI smoothing, per beacon ===
rssi_history = [[] for _ in BEACON_NAMES]
current_rssi = [0] * len(BEACON_NAMES)
beacon_seen = [False] * len(BEACON_NAMES)

# === CSV, in RAM: (point_id, beacon_name, rssi) ===
csv_rows = []
point_id = 0
recording = True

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


def print_help():
    print("=== BLE RSSI Room Mapper ===")
    print("r (or A) → record current point")
    print("s (or B) → stop and print CSV")
    print("h (or MENU) → help")
    print("============================")


def print_current_scan():
    line = "Point #{} | Beacons: ".format(point_id + 1)
    for i, name in enumerate(BEACON_NAMES):
        if beacon_seen[i]:
            line += "{}={}dBm  ".format(name, current_rssi[i])
    print(line)


def record_point():
    global point_id
    seen = beacon_seen.count(True)
    if seen == 0:
        print("No beacon seen — move closer and retry.")
        return

    point_id += 1
    print("Recording point #{} ({} beacons)".format(point_id, seen))
    for i, name in enumerate(BEACON_NAMES):
        if beacon_seen[i] and len(csv_rows) < MAX_ROWS:
            csv_rows.append((point_id, name, current_rssi[i]))
            print("  {}, {}".format(name, current_rssi[i]))


def print_csv():
    print()
    print("=== CSV OUTPUT — copy and save as rssi_map.csv ===")
    print("point_id,beacon_name,rssi")
    for row in csv_rows:
        print("{},{},{}".format(*row))
    print("=== END OF CSV ===")
    print("Total: {} points, {} rows.".format(point_id, len(csv_rows)))


async def scan_task():
    """Update the RSSI of the beacons until the recording stops."""
    while recording:
        async with aioble.scan(
            SCAN_BURST_MS, interval_us=SCAN_INTERVAL_US, window_us=SCAN_WINDOW_US
        ) as scanner:
            async for result in scanner:
                if not recording:
                    break  # leaving the block stops the scan
                name = result.name()
                if name in BEACON_NAMES:
                    i = BEACON_NAMES.index(name)
                    smooth_rssi(i, result.rssi)
                    beacon_seen[i] = True


async def command_task():
    global recording
    last_status = ticks_ms()
    while True:
        command = read_command()
        if command == "r":
            if recording:
                record_point()
            else:
                print("Recording stopped. Reset the board to map again.")
        elif command == "s":
            recording = False
            print_csv()
        elif command == "h":
            print_help()
        elif command is not None and command not in "\r\n":
            print("Unknown command. Send 'h' for help.")

        await asyncio.sleep_ms(50)
        if recording and ticks_diff(ticks_ms(), last_status) > STATUS_PERIOD_MS:
            last_status = ticks_ms()
            print_current_scan()


async def main():
    await asyncio.gather(scan_task(), command_task())


if not start_ble():
    raise SystemExit

buttons.begin()  # A, B and MENU work even when the D-pad does not answer
print_help()
print("Scanning for beacons...")
asyncio.run(main())
