# BLE examples

Bluetooth Low Energy examples for the STeaMi board (STM32WB55). This folder
is not a driver: it only holds example programs built on
[`aioble`](https://github.com/micropython/micropython-lib/tree/master/micropython/bluetooth/aioble)
and `asyncio`. They are the MicroPython counterparts of the BLE examples of
[arduino-steami-lib](https://github.com/steamicc/arduino-steami-lib/tree/main/lib/ble),
with the same advertised names, data format, distance model and beacon
coordinates.

## Dependencies

* **Firmware**: the STeaMi MicroPython firmware already holds `bluetooth`,
  `aioble`, `asyncio` and `steami` (see the board
  [`manifest.py`](https://github.com/steamicc/micropython-steami/blob/stm32-steami-rev1d-final/ports/stm32/boards/STEAM32_WB55RG/manifest.py)).
  Nothing to install.
* **Radio stack**: the radio runs on the second core of the STM32WB55, which
  needs the **BLE HCI Layer** stack. Without it the radio does not start and
  each example stops with `BLE init failed!`.
* **Releases**: V1a, V1b and V1c. `beacon.py` reads the temperature through
  `steami.Temperature` (BME280 on V1c, WSEN-HIDS then WSEN-PADS on V1a/V1b).

This folder has no module to freeze: `.not-frozen` tells
`tests/test_frozen_manifest.py` so.

## Quick start

On a first board:

```sh
mpremote run lib/ble/examples/beacon.py
```

On a second board, the RSSI of the first one as a gauge:

```sh
mpremote run lib/ble/examples/rssi_proximity.py
```

```
RSSI: -58 dBm | [=========>          ] 53%
```

## Examples

| Example | Arduino example | What it does |
|---------|-----------------|--------------|
| `beacon.py` | `BleBeacon` | Advertise the board name and a live temperature reading (`BEACON_NAME`, `STeaMi-Beacon` by default) |
| `rssi_proximity.py` | `BleRssiProximity` | Scan for `STeaMi-Beacon` and print a proximity gauge on the serial console |
| `hot_cold.py` | `BleHotCold` | BLE treasure hunt game based on the received signal strength, with beeps |
| `rssi_mapper.py` | `BleRssiMapper` | Record the RSSI of `Beacon_M1` to `Beacon_M3` at different positions in a room, as CSV |
| `trilateration.py` | `BleTrilateration` | Estimate a 2D position from the RSSI of `Beacon_M1` to `Beacon_M3` |
| `indoor_map.py` | `BleIndoorMap` | Real-time indoor position on an ASCII map, with a classroom [activity sheet](examples/indoor_map.md) |

### Beacon names

`rssi_mapper.py`, `trilateration.py` and `indoor_map.py` look for three
beacons named `Beacon_M1`, `Beacon_M2` and `Beacon_M3`. Run `beacon.py` on
three boards, with `BEACON_NAME` set to one of these names at the top of the
file. To keep a beacon running away from the computer, copy it as `main.py`:

```sh
mpremote cp lib/ble/examples/beacon.py :main.py
mpremote reset
```

### Commands: buttons and serial keys

The Arduino examples read one-letter commands from the serial monitor. Here
the buttons of the board do the same, and the same keys also work when the
console passes them to the board:

| Example | Buttons | Keys |
|---------|---------|------|
| `hot_cold.py` | A: TREASURE, B: SEEKER | `1`, `2` |
| `rssi_mapper.py` | A: record a point, B: stop and print the CSV, MENU: help | `r`, `s`, `h` |
| `indoor_map.py` | A: clear the trail, MENU: help | `c`, `h` |

`mpremote run` only prints what the board sends: it does not pass the keys,
so use the buttons. The keys reach the board in Thonny, or with the program
copied as `main.py` and `mpremote repl` (or another serial terminal).

### How to run

```sh
mpremote run lib/ble/examples/trilateration.py
```

`make run SCRIPT=lib/ble/examples/trilateration.py` does the same, and
`make deploy-script SCRIPT=lib/ble/examples/beacon.py` copies a program as
`main.py` and resets the board.

## References

* [aioble](https://github.com/micropython/micropython-lib/tree/master/micropython/bluetooth/aioble)
  and the MicroPython [`bluetooth`](https://docs.micropython.org/en/latest/library/bluetooth.html) module
* Arduino BLE examples:
  [arduino-steami-lib/lib/ble](https://github.com/steamicc/arduino-steami-lib/tree/main/lib/ble)
