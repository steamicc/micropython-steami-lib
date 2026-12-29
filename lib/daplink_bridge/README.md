# DAPLink Bridge MicroPython Driver

Low-level I2C bridge driver for the **STM32F103 DAPLink interface** on the STeaMi board.

This driver handles all direct I2C communication with the bridge: device identification, status/error registers, busy polling, and persistent config zone access (1 KB internal flash).

## Hardware

Default 7-bit I2C address: `0x3B`

STeaMi releases: V1a, V1b and V1c.

## Quick start

```python
from machine import I2C
from daplink_bridge import DaplinkBridge

i2c = I2C("I2CINT", timeout=600_000)  # see "Bus timeout" in daplink_flash
bridge = DaplinkBridge(i2c)

print("WHO_AM_I:", hex(bridge.device_id()))
print("Busy:", bridge.busy())
```

## Examples

| Example               | Description                                                                         |
| --------------------- | ----------------------------------------------------------------------------------- |
| `bridge_info.py`      | Print the bridge identity, busy flag, error register and config zone (read only)    |
| `firmware_version.py` | Display the DAPLink release, or say that the firmware is too old                    |

## API

### Initialization

```python
bridge = DaplinkBridge(i2c, address=0x3B)
```

Create a new DAPLink bridge instance.

Parameters:

* `i2c`: initialized MicroPython `I2C` bus
* `address`: I2C address of the bridge, default is `0x3B`

### Device identification

#### `device_id()`

```python
bridge.device_id()
```

Read the `WHO_AM_I` register. Expected value: `0x4C`.

### Firmware version

The version needs a DAPLink firmware with the I2C command `GET_VERSION` (`0x02`): the [steamicc/DAPLink](https://github.com/steamicc/DAPLink/releases) releases from the one that adds it on. Releases `2026-11-25.3` and older do not have it, and both methods return `None` with them. The rest of the driver works the same with any firmware.

#### `firmware_version()`

```python
version = bridge.firmware_version()
if version is not None:
    release, date = version
```

Return the firmware version as a `(release, date)` tuple of ints, for example `(7, 20261130)` for a release named `2026-11-30.7`. `release` is the `N` of the `YYYY-MM-DD.N` release name and `date` is the build date as `YYYYMMDD`. A local build of the firmware returns `(0, 0)`. Compare releases with `release` only: it grows with every release, whatever the day.

Return `None` when the firmware does not have the command, or when the bridge does not answer (bus error, still busy, bad answer).

A firmware with the command sets bit 0 of `STATUS` (`STATUS_VERSION`, `0x01`). Older firmwares ignore `0x02` and then hold the I2C bus for 500 ms on the next read, so the driver sends `0x02` only after reading `STATUS` without error, with bit 7 (`BUSY`) clear and bit 0 set. It then checks that the 12-byte answer starts with `STM1`. A known result is cached (the version, or `None` for a firmware without the command), so the bus is read once. A bridge that does not answer is not cached and is asked again at the next call.

#### `firmware_release_name()`

```python
print(bridge.firmware_release_name())  # "2026-11-30.7"
```

Return the release name `YYYY-MM-DD.N`, `"dev"` for a local build (release `0`), or `None` in the cases where `firmware_version()` returns `None`.

### Status

#### `busy()`

```python
bridge.busy()
```

Returns `True` if the bridge is currently busy, otherwise `False`.

#### `read_error()`

```python
from daplink_bridge.const import ERROR_BAD_PARAM, ERROR_CMD_FAILED

error = bridge.read_error()
if error & ERROR_CMD_FAILED:
    print("The last command failed")
```

Read the `ERROR` register (`0x81`) and return its raw byte. Reading it clears it. Bit 0 (`ERROR_BAD_PARAM`) flags a bad parameter and bit 7 (`ERROR_CMD_FAILED`) a failed command. The firmware also clears the "command failed" bit on any later command, register reads included: call `read_error()` before `busy()`, never after. Raises `OSError` if the bridge does not answer.

### Config zone

The config zone is a **1 KB persistent storage area** in the STM32F103 internal flash. It is separate from the external flash file storage and survives `clear_flash()` operations.

#### `has_config_zone()`

```python
if bridge.has_config_zone():
    bridge.write_config("board_rev=3")
```

Return `True` when the DAPLink firmware has the config zone. Call it before any other config command: old DAPLink firmwares do not have the zone and lock up on config commands.

The probe asks for flash sector 0 with a 2-byte sector number. Firmwares without the zone only handle a 1-byte number and flag the request as failed. The result is cached once it is known (`True` or `False`), so the probe runs once. A bridge that cannot be probed (busy, no answer) returns `False` without caching, so the next call probes again.

A firmware that sets bit 0 of `STATUS` (it has `GET_VERSION`, see [Firmware version](#firmware-version)) always has the zone: `has_config_zone()` then returns `True` without the probe.

#### `clear_config()`

```python
bridge.clear_config()
```

Erase the entire config zone. Raises `OSError` if the DAPLink chip reports a failure.

#### `write_config(data, offset=0)`

```python
bridge.write_config("board_rev=3", offset=0)
bridge.write_config(b"\x01\x02\x03", offset=100)
```

Write data into the config zone at the given byte offset.

Parameters:

* `data`: `str` or `bytes`
* `offset`: byte offset in the range `0` to `1023`

Notes:

* existing data outside the written range is preserved
* raises `ValueError` if the write would go out of bounds
* raises `OSError` at the first block (28 bytes) that the bridge reports as not written

#### `read_config()`

```python
cfg = bridge.read_config()
```

Read back config zone content.

Returns:

* `bytes` up to the first `0xFF`
* `b""` if the config zone is empty

## Architecture

```
steami_config  ──┐
                 ├──→  daplink_bridge  ──→  I2C (STM32F103)
daplink_flash  ──┘
```

* [`daplink_flash`](../daplink_flash/README.md) — high-level flash file operations
* [`steami_config`](../steami_config/README.md) — persistent board configuration (JSON)

## Notes

* The bridge uses a `WHO_AM_I` value of `0x4C`.
* The config zone (1 KB) is separate from the external flash file area.
* All I2C operations go through private helpers (`_read_reg`, `_write_reg`, `_writeto`, `_readfrom`).
