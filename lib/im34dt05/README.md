# IMP34DT05 MicroPython Driver

MicroPython driver for the STMicroelectronics
[IMP34DT05](https://www.st.com/en/mems-and-sensors/imp34dt05.html) digital
MEMS microphone of the STeaMi board (all releases: V1a, V1b and V1c).

The chip is an **IMP**34DT05. The driver folder is called `im34dt05` for
historical reasons; the class and the constants use the real name
(`IMP34DT05`). The API is the one of the Arduino driver
(`SteamiIMP34DT05`, [arduino-steami-lib](https://github.com/steamicc/arduino-steami-lib/tree/main/lib/im34dt05))
in snake_case.

## Contents

* [Hardware](#hardware)
* [Quick start](#quick-start)
* [Examples](#examples)
* [API](#api)
* [Sound level in dB SPL](#sound-level-in-db-spl)
* [Things to know](#things-to-know)

## Hardware

| Feature            | Value                                                |
| ------------------ | ---------------------------------------------------- |
| Output             | PDM (pulse density modulation), no register, no I2C  |
| Pins               | `MIC_CLK` = PA3 (`SAI1_CK1`), `MIC_IN` = PA10 (`SAI1_D1`) |
| Interface          | SAI1 block A in PDM mode, DMA2 channel 1             |
| Output of the driver | 16 kHz, 16-bit PCM (16 samples every millisecond)  |
| Sensitivity        | -26 dBFS for 94 dB SPL at 1 kHz (datasheet)          |
| Signal-to-noise    | 64 dB                                                |

The PDM to PCM filter (sinc3, sinc4 FIR with the volume, high-pass) runs in C
in the DMA interrupt, in the private module `_im34dt05` of the STeaMi
firmware. This Python package sits on top of it and needs a firmware built
with that module.

## Quick start

```python
from im34dt05 import IMP34DT05

mic = IMP34DT05()
if mic.begin():
    mic.set_level_window_ms(200)  # one level value every 200 ms
    while True:
        if mic.level_ready():
            print(mic.level_db_spl(), "dB SPL")
```

The constructor takes no argument and touches no hardware: `begin()` starts
the clock, finds the microphone and waits for the first samples (about
46 ms).

## Examples

| Example | What it does |
|---------|--------------|
| [`sound_level.py`](examples/sound_level.py) | Print the estimated dB SPL level five times per second (200 ms window). |
| [`clap_detector.py`](examples/clap_detector.py) | Toggle the blue LED on each hand clap (10 ms windows, peak above the background noise, 300 ms hold-off). |
| [`frequency_meter.py`](examples/frequency_meter.py) | A small tuner: the dominant frequency four times per second, with the nearest note and the gap in cents. |
| [`buzzer_selftest.py`](examples/buzzer_selftest.py) | The board listens to its own buzzer: plays 2000 to 4000 Hz and checks that each tone is heard within 2 %. |
| [`voice_activity_detector.py`](examples/voice_activity_detector.py) | Light the green LED while someone speaks (20 ms frames read with `readinto()`, level and zero crossing rate). |
| [`sound_logger.py`](examples/sound_logger.py) | Log the sound level (Leq, max, peak) every 10 s to SOUND.CSV on the STeaMi USB drive. **Writes to the DAPLink flash**, and erases the file when button A is held at start-up. |

```bash
mpremote mount lib/im34dt05 run lib/im34dt05/examples/sound_level.py
```

`buzzer_selftest.py` also uses the buzzer of the `steami` package, and
`sound_logger.py` the `daplink_bridge` and `daplink_flash` drivers: they
come from the STeaMi firmware, where every driver of this library is frozen.
Each example matches the Arduino example of the same name
(`clap_detector.py` and `ClapDetector`, for instance).

## API

No method raises on a hardware failure: as in Arduino, they return `False`,
`nan` or `0`. `MemoryError` (not enough RAM for the buffers or the FFT
arrays, see [Things to know](#things-to-know)) and `TypeError` (a buffer that
is not an `array('h')`) do propagate.

### Lifecycle

| Method | Description |
|--------|-------------|
| `IMP34DT05()` | Construct. No argument, no hardware access. |
| `begin(sample_rate=16000)` | Start the microphone. `True` when the stream runs; `False` for another sample rate or when no PDM stream comes back. On a running stream, returns `True` without restarting it. |
| `end()` | Stop and free SAI1, its DMA channel and the buffers. |
| `power_on()` / `power_off()` | Restart / stop the PDM clock, keeping the buffers. Without clock the microphone sleeps. |
| `is_running()` | `True` between `begin()` / `power_on()` and `end()` / `power_off()`. |
| `is_alive()` | `True` when a block came in the last 50 ms. |
| `sample_rate()` | Always 16000. |

### Samples

The interrupt puts the samples in a 1024-sample ring (64 ms).

| Method | Description |
|--------|-------------|
| `available()` | Samples waiting to be read. |
| `data_ready()` | `available() > 0`. |
| `readinto(buf, block=False)` | Copy waiting samples into `buf`, oldest first, and return how many. `buf` must be an `array('h')` (or a `memoryview` of one), otherwise `TypeError`. With `block=True`, waits until `buf` is full (`len(buf) / 16` ms). |
| `clear()` | Drop the waiting samples. |
| `overruns()` | Samples lost because the ring was full (`readinto()` not called often enough). |
| `dropped()` | DMA turns missed because the interrupt came too late. |

### Volume

| Method | Description |
|--------|-------------|
| `set_volume(v)` | Digital gain `2 * v`, `v` from `0` (mute) to `6`, default `5` (+20 dB). `False` when out of range. Works stopped too: kept and applied at the next start. |
| `volume()` | Current volume. |

While the stream runs, a new volume applies from the next level window: the
window in progress is dropped, so that no window mixes two gains, and the
last completed window keeps the volume it was measured at, which
`level_db_spl()` uses. Setting the same volume again changes nothing.

### Sound level

The interrupt measures the samples over a window (100 ms by default). The
level methods return the values of the last **completed** window.

| Method | Description |
|--------|-------------|
| `set_level_window_ms(ms)` | Window length, clamped to 1 .. 4000 ms. Works stopped too: kept and applied at the next start. |
| `level_window_ms()` | Current window length. |
| `level_ready()` | `True` when a window completed since the last level reading of this driver object. Does not clear the flag. |
| `rms()` | RMS of the window, `nan` before the first window. |
| `peak()` | Largest absolute sample of the window (0 to 32768), `0` before the first window. |
| `level_dbfs()` | `20 * log10(sqrt(2) * rms / 32768)`: a full-scale sine reads 0 dBFS. Never below -120. `nan` before the first window. |
| `level_db_spl()` | Estimated sound pressure level, plus `level_offset()`, at the volume the window was measured at. `nan` at volume 0, before the first window and once stopped. |
| `level()` | `(rms, peak, dbfs, db_spl)` of the same window, at once. |
| `set_level_offset(db)` / `level_offset()` | dB added by `level_db_spl()`, for a calibration against a sound level meter. |

`rms()`, `peak()`, `level_dbfs()`, `level_db_spl()` and `level()` each
clear `level_ready()`. To read several values of one window, call
`level()` once.

### Frequency and slot

| Method | Description |
|--------|-------------|
| `dominant_frequency_hz()` | Record 512 new samples (32 ms, blocks about 35 ms, clears the waiting samples) and return the frequency of the strongest component, in Hz. `nan` when stopped or on silence. |
| `frequency_level()` | `(hz, mean_square)` of the same 512 samples: the frequency and the level it was measured at. |
| `set_slot(s)` | Microphone slot of the SAI frame: `0` or `1` forces it at once (a new slot drops the level window in progress), `SLOT_AUTO` (0xFF) makes the next `begin()` find it. `False` for any other value. |
| `slot()` | Slot in use. |

### Module functions

| Function | Description |
|----------|-------------|
| `compute_rms(buf)` | RMS of the samples of `buf` (`0` when empty). |
| `rms_to_dbfs(rms)` | dBFS of an RMS value, as `level_dbfs()` (-120 when `rms <= 0`, `nan` for `nan`). |
| `db_spl_from_dbfs(dbfs, volume, offset=0)` | dB SPL of a dBFS level at a volume, as `level_db_spl()`; `nan` at volume 0. |

A firmware built with `IM34DT05_DIAG` (board tests) adds
`compute_dominant_frequency(buf, fs)` and the methods `conversion_stats()`
(`(blocks, average cycles, max cycles)` of the interrupt handler) and
`reset_conversion_stats()`. The release firmware does not have them.

## Sound level in dB SPL

```
dBFS   = 20 * log10(sqrt(2) * rms / 32768)                  (floor -120)
dB SPL = dBFS - 20 * log10(2 * volume) + 26 + 94 + offset   (nan at volume 0)
       = dBFS + 100 + offset at volume 5
```

* The range is about **30 to 100 dB SPL at volume 5**: the bottom is the
  self-noise of the microphone (SNR 64 dB), the top is the digital clipping.
  For a very loud place (a buzzer right next to the board), `set_volume(1)`
  reads up to about 114 dB SPL.
* The measure is **unweighted** (Z weighting): a low-pitched noise reads
  louder than on a sound level meter set to dB(A).
* The value is not calibrated: compare with a sound level meter and set
  `set_level_offset()`.
* On a screen, `gauge(db, 30, 100)` covers the range.

Window length:

* 200 ms for a sound level meter refreshed with `show()`;
* 10 to 20 ms to catch claps;
* make the window at least as long as the loop period: a level is the last
  completed window, so a shorter window skips the ones in between.

## Things to know

* **RAM.** `begin()` allocates about 7300 bytes (DMA buffers, sample ring,
  filter tables). Begin the Screen **before** the microphone in the program:
  the screen frame needs a large contiguous block, which the microphone
  buffers would otherwise split. When the buffers do not fit, `begin()`
  collects the heap and tries once more; without enough RAM after that, it
  raises `MemoryError`. `dominant_frequency_hz()` and `frequency_level()`
  put their FFT work arrays (about 5 KB) on the C stack, as the Arduino
  driver does, and borrow no large block from the heap (only the small
  result). Only a call made with too little C stack left (deep in nested
  calls) borrows the arrays from the heap: when they do not fit, it collects the heap and measures once more;
  without enough RAM after that, it raises `MemoryError` and the stream
  keeps running.
* **One owner of SAI1.** The board has one microphone and the module one
  stream. Use either this driver or `steami.Microphone`, not both; to reach
  the driver behind `steami.Microphone`, use `Steami.imp34dt05()` instead of
  creating a second `IMP34DT05`.
* **Shared settings.** The volume, the level window, the slot and the level
  offset belong to the microphone, not to an `IMP34DT05` object: every object
  reads and changes the same values, which stay across `end()` and
  `Steami.end()` (until a soft reset), as the one static driver of Arduino.
  Except the level offset of a stored calibration (`mi`): `Steami.end()`
  resets it to 0, as Arduino, and the next start applies it again.
  Only `level_ready()` is per object.
* **No automatic restart.** After `machine.freq()` or a lightsleep the
  stream stops: `is_alive()` turns `False` while `is_running()` stays
  `True`. The driver never restarts itself; call `end()` then `begin()`.
  `steami.Microphone` does that once for you.
* **Recording to a file.** Record into an `array('h')` with `readinto()`,
  then write the file: a long flash write can delay the interrupt
  (`dropped()` counts it).
