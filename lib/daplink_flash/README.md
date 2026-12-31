# DAPLink Flash MicroPython Driver

High-level flash file operations for the STeaMi board, built on top of the [`daplink_bridge`](../daplink_bridge/) module.

This driver provides 8.3 filename management, data writing, and sector-based reading for the external **W25Q64JV SPI flash** connected via the STM32F103 DAPLink bridge.

## Dependencies

* `daplink_bridge` — low-level I2C bridge communication

## Quick start

```python
from machine import I2C
from daplink_bridge import DaplinkBridge
from daplink_flash import DaplinkFlash

i2c = I2C("I2CINT", timeout=600_000)  # see "Bus timeout" below
bridge = DaplinkBridge(i2c)
flash = DaplinkFlash(bridge)

flash.set_filename("LOG", "TXT")
flash.clear_flash()

flash.write_line("Hello from STeaMi!")
flash.write_line("DAPLink flash test")

content = flash.read()
print(content.decode())
```

## Examples

| Example          | Description                                                                  |
| ---------------- | ---------------------------------------------------------------------------- |
| `flash_info.py`  | Display bridge ID, status, error register, busy flag, and filename           |
| `write_csv.py`   | Create a CSV file in flash, write a few lines, then read it back             |
| `read_file.py`   | Read and display the currently stored file                                   |
| `erase_flash.py` | Erase the external flash memory                                              |
| `data_logger.py` | Append the analog value of pin P3 to the file every 10 s, without erasing it |

The sensor log program (`daplink-flash/sensor-log`: 200 simulated rows written to
`SENSORS.CSV`, then read back for statistics) is in
[micropython-steami-sample](https://github.com/steamicc/micropython-steami-sample).

### Example mount command

```bash
mpremote soft-reset mount lib run lib/daplink_flash/examples/flash_info.py
```

## API

### Initialization

```python
flash = DaplinkFlash(bridge)
```

Create a new DAPLink flash driver instance.

Parameters:

* `bridge`: a `DaplinkBridge` instance

### Filename management

#### `set_filename(name, ext)`

```python
flash.set_filename("DATA", "CSV")
```

Set the current file name using the DOS 8.3 format.

Parameters:

* `name`: file name, up to 8 characters
* `ext`: extension, up to 3 characters

The driver automatically uppercases and pads the values as needed.

Raises `OSError` when the DAPLink chip refuses the name (it starts with a space or holds one of `"*+,./:;<=>?[\]|`), or when the name read back is not the one sent. The file keeps its content.

#### `get_filename()`

```python
flash.get_filename()
```

Returns the current file name as:

```python
(name, ext)
```

While no name was ever set, the bytes read are not text: the call raises `ValueError`
(`UnicodeError`). The examples catch it, then call `set_filename()`.

### Flash operations

#### `clear_flash()`

```python
flash.clear_flash()
```

Erase the entire external flash memory.

This removes the stored file content. The config zone (managed by `DaplinkBridge`) is not affected.

#### `write(data)`

```python
flash.write("hello")
flash.write(b"world")
```

Append data to the current file.

Parameters:

* `data`: `str` or `bytes`

Returns:

* number of bytes written

Notes:

* strings are automatically encoded to bytes
* large writes are automatically split into protocol-sized chunks
* raises `OSError` at the first chunk (30 bytes) that the bridge reports as not written (file full, flash error); the chunks before it stay in the file

#### `write_line(text)`

```python
flash.write_line("temperature;humidity;pressure")
```

Append a line of text followed by `\n`.

Returns:

* number of bytes written

### Read operations

#### `read_sector(sector)`

```python
data = flash.read_sector(0)
```

Read one raw 256-byte sector from flash.

Parameters:

* `sector`: sector number from `0` to `32751` (the end of the file area)

Returns:

* `bytes` object of length 256

Raises `ValueError` for another sector number, and `OSError` when the DAPLink
firmware is too old to read sectors (the 2024 firmwares, without config zone)
or when the bridge does not answer. `read()` raises the same `OSError`.

This is useful for low-level inspection of flash content.

#### `read(length=None)`

```python
content = flash.read()
content = flash.read(128)
```

Read file data from flash.

Parameters:

* `length`: optional maximum number of bytes to read

Returns:

* file content as `bytes`

Behavior:

* if `length` is `None`, the driver reads until the first `0xFF`
* if `length` is provided, it reads up to that many bytes

## Notes

### Bus timeout

Create the internal bus with a timeout longer than 500 ms before writing or
erasing the file:

```python
i2c = I2C("I2CINT", timeout=600_000)  # microseconds
```

While it writes or erases, the DAPLink chip holds the bus. Up to release
2026-11-29.5, it holds it longer and longer as the file grows; from
[2026-12-25.6](https://github.com/steamicc/DAPLink/releases/tag/2026-12-25.6),
the size no longer matters. Keep the timeout: it protects every release. Once a read has waited 500 ms, it sends one `0xFF` byte. With
the default timeout (50 ms), the read is given up earlier, and the bus can stay
blocked, sensors included. `Steami.i2c()` already uses this timeout.

This protects the 1-byte reads (status and error registers, where `0xFF` means
busy), the only ones used to write and erase. Measured once on a V1c with 2026-11-29.5: the longest
wait was 165 ms while writing a file up to 16,320 bytes, and 342 ms while erasing it.

It does not protect the longer reads with the releases up to 2026-11-29.5: `read()`,
`read_sector()`, `get_filename()`, and the config zone and firmware version of
`daplink_bridge`. If the DAPLink chip is held up for more than 500 ms, it sends one byte
and the bus can stay blocked. This can happen while the computer reads a file of more than
about 24 KB (by computation) from the USB drive: do not call them then. From 2026-12-25.6,
the chip sends `0xFF` up to the end of the read, and frees by itself a bus it holds.

On a blocked bus, each access waits for the whole timeout (about 1.5 s) and `i2c.scan()` tries 112 addresses: nearly 3 minutes. Try one
access first, for example `bridge.device_id()`: it raises `OSError` (`ETIMEDOUT`).

The timeout belongs to the bus, not to the object: a later `I2C("I2CINT")`
without `timeout` sets it back to 50 ms for every driver.

### Other notes

* Flash file data is written to external memory through the DAPLink STM32F103 bridge.
* The config zone is managed separately by `DaplinkBridge` and survives `clear_flash()` operations.
* File naming follows the classic **8.3** format: up to 8 characters for the base name and 3 for the extension.
* For bridge-level operations (device ID, status, config zone), see the [`daplink_bridge`](../daplink_bridge/) documentation.
