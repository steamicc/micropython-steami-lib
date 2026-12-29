# V1a/V1b drivers installed from the board revision — design

Status: approved by the maintainer, 2026-12-20. Issue: https://github.com/steamicc/micropython-steami-lib/issues/815.

## Intent

The firmware is almost full: v0.78.0 leaves about 5 KB of its 560 KB. Three frozen drivers,
`apds9960`, `wsen-hids` and `wsen-pads`, serve chips that only the V1a and V1b boards have. The V1c
is the board in use; it carries them for nothing.

They leave the firmware and become files that the tools install in `/flash/lib`, as they already do
for the Jacdac library. One rule decides: **the revision of the board**.

- **V1c: nothing is installed, nothing changes.**
- **V1a, V1b: the three drivers are installed when a tool sends a program**, without a question.

## Goals

- About 25 KB of flash back, for what comes next.
- On a V1a or V1b, a student who sends a program from one of the three tools sees no difference but an
  installation step, the first time.
- On a V1c, no download, no file and no message.
- One firmware for every board, as today.

## Non-goals

- `ssd1327` stays frozen: it gives 3 KB only, and an old board would have no screen until something is
  installed.
- A second firmware for the old boards.
- Choosing a driver from the imports of the program. The revision is enough, and the imports are not:
  `steami` loads its drivers by name, so `from steami import Temperature` says nothing about them.
- Arduino: only the drivers that a sketch uses are compiled there.

## Anti-goals

- A V1a or V1b program that works today and stops working. This one can stop the project.
- A revision table copied into each tool.
- A driver removed from the firmware before the tools can install it.

## Measurements

Firmware v0.78.0, built with GCC 12.3 on 2026-12-20 (the difference matters, not the total: the release
uses another compiler).

| Frozen drivers removed | text + data | Gain |
| --- | --- | --- |
| none | 570,892 | |
| `apds9960`, `wsen-hids`, `wsen-pads` | 546,048 | 24,844 |
| the same and `ssd1327` | 543,084 | 27,808 |

A frozen driver runs from the flash; an installed one is loaded in RAM when it is first imported.
RAM still held after the import, on the 32-bit WebAssembly port, the dependencies of the module included:

| Drivers loaded | RAM |
| --- | --- |
| `wsen_hids` and `wsen_pads` | 22,208 bytes |
| the same and `apds9960` | 45,728 bytes |

Part of it is used today too (about 5 KB of module dictionaries). The heap of the board is about 150 KB
(192 KB of SRAM1 less 37.5 KB of static data and the stack). `steami` imports a driver on first use
only, so a program that reads no light never loads `apds9960`. **To be confirmed on a V1b: see Trial.**

## Approaches

1. **Install from the revision (chosen by the maintainer, 2026-12-20).** One firmware, and the mechanism
   of the Jacdac library. Costs RAM on the old boards, and needs one of the tools.
2. **Two firmwares, one per family of boards.** Nothing to install and no RAM used. But someone has to
   choose the file, a tool cannot know the revision of a board that has no MicroPython yet, and every pin,
   robot and release asset is doubled.
3. **Install from the imports, as for Jacdac.** Does not work for programs that use `steami` (see
   Non-goals), and would install files on a V1c.

## Design

### The question asked to the board

The firmware already knows its revision, from the configuration zone or by probing the sensors. The tools
ask it, before the program is sent:

```python
from steami import Steami

Steami.set_logger(None)
print(Steami.is_v1ab())
Steami.end()
Steami.set_logger(print)
```

- `True`: V1a, V1b, or one of the two. Install.
- `False`: V1c, **or a board that does not answer**. Install nothing. On a board where no sensor
  answers, the drivers would not help.
- No such method, or an error: an older firmware, which has the drivers. Install nothing.

No new function in the firmware, so it also works with the firmwares already on the boards.

The answer is kept for the connection: a revision does not change. It is asked again after a new
connection or an installation of MicroPython. Reading the configuration zone takes about half a second,
so a V1c pays this once per connection, not once per program.

The question comes before the reset that precedes a program, so that the program starts with a clean
`Steami`.

### The files

Each driver is a package, and programs import its submodules (`from wsen_pads.const import ODR_10_HZ`),
so the folders are kept: `/flash/lib/wsen_pads/device.mpy`. Twelve files, 24,911 bytes, out of about
220 KB of files.

A release holds no folders, so the files are attached under a flat name, and `package.json` gives their
place:

```json
["wsen_pads/device.mpy", "https://github.com/steamicc/micropython-steami-lib/releases/latest/download/wsen_pads.device.mpy"]
```

They are compiled as bytecode, by the `mpy-cross` of the firmware of the same release, and listed in
`SHA256SUMS`. `scripts/build_jacdac_mpy.py` becomes a script for every library that has a
`package.json`; the checks that are specific to Jacdac stay.

### When the installation starts to happen

`lib/<driver>/.not-frozen` already says that a driver is not in the firmware. The build scripts of the
tools read it **at the tag of the firmware that they pin**: without this file, the driver is not offered.

So the tools can be published early and install nothing. The day they pin the first firmware without the
drivers, the same pull request switches the installation on, with no other change and no date to agree on.

### In the tools

| | Online editor and wiki | Vittascience |
| --- | --- | --- |
| Where | `@steamicc/board-connection` | `SteamiInterfaceConnection.js`, `SteamiLibraries.js` |
| Files | prepared by the build of each site | `bundle-steami-libraries.py` |

In each:

- a library has an optional condition, `v1ab`. Without it: from the imports, as Jacdac today. With it:
  from the answer of the board, whatever the program imports;
- a file name may have one folder (`wsen_pads/device.mpy`), created when it is missing. Nothing else is
  accepted: no `..`, no second level;
- the rest does not change: sha256 compared, missing files only, everything downloaded before the first
  write, one progress step. A V1b that is up to date sends one short command more.

The page "Préparer les cartes" of the editor, which installs MicroPython on many boards, installs the
drivers too, so that an old board leaves it ready.

### When a driver is missing

It happens when MicroPython was copied by hand and the program sent by another way. Today the
`ImportError` would reach the student from inside `steami`. Instead, `steami` catches it for these three
drivers, and reports it like its other messages, once:

> [STeaMi] Temperature: the driver wsen_hids is not on this board. Send the program from
> https://python.steami.cc, or install it: see https://wiki.steami.cc (E21)

The function then behaves as when the chip does not answer. On an unknown board, the fallback from the
BME280 to the WSEN sensors must stay silent in the same way, and not stop the program.

A program that imports a driver itself (`from wsen_hids import WSEN_HIDS`) gets the `ImportError` of
Python, on a V1c too. Today it gets an error of the driver there, since the chip is absent. In the samples,
five programs do this, all in folders that the tools already show as "V1a/V1b".

`mpremote mip install github:steamicc/micropython-steami-lib/lib/wsen-hids` works for those who use the
command line.

## Order

1. **Understand https://github.com/steamicc/interfaces/issues/282**: on a real V1c, the installation of the
   Jacdac library from Vittascience failed twice, then succeeded 9 times out of 9. The drivers would take
   the same way.
2. **This repository**: `package.json` of the three drivers, the build script, the release assets, the
   message E21. The drivers stay frozen. A frozen module comes first in `sys.path`, so installed files are
   ignored by such a firmware: harmless.
3. **The tools**: `board-connection` and the editor, then the wiki, and Vittascience. Nothing is installed
   yet.
4. **Trial on a V1b**, with a test firmware without the drivers.
5. **The removal**: the three lines of the manifest in `micropython-steami`, and the three `.not-frozen`
   files here, merged one just after the other. Then the release, and the robots.
6. **The wiki**, once it pins this release.

Going back is easy until a later change uses the space: put the three lines back.

## Trial

On a V1b, with the test firmware, before step 5:

- the 247 samples that apply to it, at least every program that uses temperature, humidity, pressure, light,
  color or gesture, start without a `MemoryError`;
- the heaviest mixes: screen, light and temperature; the same with the radio;
- `gc.mem_free()` with each group of drivers, compared with the firmware of today;
- installation from each of the three tools, on an empty board, twice in a row, and after a cut in the
  middle;
- the time added to the first program, and to the next ones.

On a V1c: `/flash/lib` stays empty after a program from each tool, and the time added per connection.

**If a program of today no longer fits in the RAM of a V1b**, the removal stops there and the maintainer
decides. A first way to save RAM is known: the registers of `const.py` that no program uses can become
private constants, which take no room.

A V1a has the same chips as a V1b, and no V1a is on the bench: the V1b stands for both.

## Tests

- Here: the build script (folders, flat names, `SHA256SUMS`), E21 and the silent fallback on the fake bus,
  `test_frozen_manifest.py` unchanged.
- `board-connection`: a V1c installs nothing, whatever the imports; a V1b installs the missing files only; an
  older firmware and a board without an answer install nothing; a name with two folders is refused.
- Vittascience: the same cases in `SteamiLibraries.test.js`, on its simulated board.
- The simulators are not concerned: they run the sources.

## Left to the builder

- The exact text of E21, and its French version in the tools.
- Whether the three drivers are one library of the index or three. One is simpler: they are always
  installed together.
- The number of the index format of the editor, which must change since older pages refuse the folders.
