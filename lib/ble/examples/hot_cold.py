"""BLE treasure hunt game: hot or cold, by the strength of the signal.

Port of the Arduino BleHotCold example. Two STeaMi run this same file. One
is the TREASURE (it advertises as "STeaMi-Treasure"), the other the SEEKER
(it scans for it). The seeker averages the last 5 RSSI values, turns them
into a proximity from 0 to 100 % and gives audio and serial feedback:

    COLD     proximity < 25 %   slow beeps   (440 Hz)
    WARM     proximity < 50 %   medium beeps (600 Hz)
    HOT      proximity < 75 %   fast beeps   (800 Hz)
    BURNING! proximity >= 75 %  rapid beeps  (1200 Hz)

and four lines per second such as:

    HOT | RSSI: -52 dBm | [============>       ] 63%

Choosing the role: press A for TREASURE or B for SEEKER. As in the Arduino
example, sending 1 or 2 on the serial console does the same, when the
console passes the keys to the board (Thonny, or mpremote repl with this file
copied as main.py). mpremote run does not pass the keys: use the buttons.
Reset the board to change the role.

The buzzer uses steami.tone(), which stops each beep by itself: the beeps
never hold up the scan.

The radio needs the BLE HCI Layer stack on the second core of the STM32WB55.
"""

import asyncio
import select
import sys
from time import sleep_ms

import aioble
import bluetooth
from steami import Buttons, no_tone, tone

# === Configuration ===
BEACON_NAME = "STeaMi-Treasure"
RSSI_NEAR = -30
RSSI_FAR = -90
RSSI_SAMPLES = 5

TREASURE_INTERVAL_US = 62_500  # 62.5 ms, as BLE.setAdvertisingInterval(100)
PRINT_PERIOD_MS = 250

# === Scan ===
SCAN_BURST_MS = 1000
SCAN_INTERVAL_US = 30_000
SCAN_WINDOW_US = 30_000  # window = interval: the radio listens all the time

GAUGE_WIDTH = 20

# Zones: label, frequency in Hz (0: silent), beep and pause in ms.
SILENT = ("—", 0, 0, 0)
COLD = ("COLD", 440, 80, 800)
WARM = ("WARM", 600, 80, 400)
HOT = ("HOT", 800, 80, 200)
BURNING = ("BURNING!", 1200, 80, 80)

# === Seeker state, shared by its tasks ===
rssi_history = []
zone = SILENT
latest_rssi = RSSI_FAR
latest_proximity = 0
seen_any = False

# Keys typed on the serial console.
keys = select.poll()
keys.register(sys.stdin, select.POLLIN)


def read_key():
    """The next character typed on the serial console, or None."""
    if keys.poll(0):
        return sys.stdin.read(1)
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


def zone_for(proximity):
    if proximity < 25:
        return COLD
    if proximity < 50:
        return WARM
    if proximity < 75:
        return HOT
    return BURNING


def gauge(proximity):
    """ASCII gauge such as [=========>          ]."""
    filled = proximity * GAUGE_WIDTH // 100
    if filled == 0:
        return "[" + " " * GAUGE_WIDTH + "]"
    return "[" + "=" * (filled - 1) + ">" + " " * (GAUGE_WIDTH - filled) + "]"


def print_menu():
    print("=== BLE Hot/Cold ===")
    print("1 - TREASURE (beacon)")
    print("2 - SEEKER  (scanner)")
    print("Enter your choice (or press A for TREASURE, B for SEEKER):")


def choose_role():
    """Wait for A or 1 (TREASURE: True), B or 2 (SEEKER: False)."""
    buttons = Buttons()
    buttons.begin()  # A and B work even when the D-pad does not answer
    print_menu()
    while True:
        if buttons.was_pressed("A"):
            return True
        if buttons.was_pressed("B"):
            return False
        key = read_key()
        if key == "1":
            return True
        if key == "2":
            return False
        if key is not None and key not in "\r\n":
            print("Invalid choice.")
            print_menu()
        sleep_ms(20)


# =============================================================================
# === TREASURE MODE ===========================================================
# =============================================================================


async def heartbeat():
    while True:
        print("Broadcasting... (reset to change mode)")
        await asyncio.sleep_ms(2000)


async def run_treasure():
    print("TREASURE mode — advertising as:", BEACON_NAME)
    # Non-connectable and without timeout: advertises until the reset.
    await asyncio.gather(
        aioble.advertise(TREASURE_INTERVAL_US, name=BEACON_NAME, connectable=False),
        heartbeat(),
    )


# =============================================================================
# === SEEKER MODE =============================================================
# =============================================================================


async def scan_task():
    global zone, latest_rssi, latest_proximity, seen_any
    while True:
        async with aioble.scan(
            SCAN_BURST_MS, interval_us=SCAN_INTERVAL_US, window_us=SCAN_WINDOW_US
        ) as scanner:
            async for result in scanner:
                if result.name() == BEACON_NAME:
                    latest_rssi = smooth_rssi(result.rssi)
                    latest_proximity = rssi_to_proximity(latest_rssi)
                    zone = zone_for(latest_proximity)
                    seen_any = True


async def buzzer_task():
    """One beep of the current zone, then its pause; silent before any signal."""
    while True:
        _, freq, beep_ms, pause_ms = zone
        if freq > 0:
            tone(freq, beep_ms)  # stops by itself after beep_ms
            await asyncio.sleep_ms(beep_ms + pause_ms)
        else:
            await asyncio.sleep_ms(50)


async def print_task():
    while True:
        await asyncio.sleep_ms(PRINT_PERIOD_MS)
        if seen_any:
            print(
                "{} | RSSI: {} dBm | {} {}%".format(
                    zone[0], latest_rssi, gauge(latest_proximity), latest_proximity
                )
            )


async def run_seeker():
    print("SEEKER mode — scanning for:", BEACON_NAME)
    await asyncio.gather(scan_task(), buzzer_task(), print_task())


# =============================================================================
# === ENTRY POINT =============================================================
# =============================================================================

if not start_ble():
    raise SystemExit

if choose_role():
    asyncio.run(run_treasure())
else:
    try:
        asyncio.run(run_seeker())
    finally:
        no_tone()  # no beep left on after Ctrl-C
