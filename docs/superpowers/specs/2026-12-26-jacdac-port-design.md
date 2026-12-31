# Jacdac ports: one library, one file per board

Date: 2026-12-26. Step 1 of 3 (see "Steps"). Issue:
https://github.com/steamicc/micropython-steami-lib/issues/899.

## Intent

`lib/jacdac` drives the Jacdac modules from a STeaMi. It should also run on other MicroPython
boards (Raspberry Pi Pico, micro:bit V2) and in the simulator of python.steami.cc, by writing one
file per target: the **port**, through which every access to the line goes. The bus, the modules,
their messages (J01, J02, J03...) and the API of the pupils stay the same everywhere.

## Goals

- A contract small enough for a port written over a C driver, and for one that works byte by byte.
- No change on the STeaMi: same frames, same breaks, same announces, same messages.
- A test suite of the contract that every port able to run on the PC passes.

## Non-goals

- A port for another board. This document only checks that the contract fits them.
- A new API for the pupils, or a way for them to choose the port.

## Starting point

Read in `lib/jacdac` at v0.89.2:

- `jacdac.py` opens `UART(1, 1000000)` and the pins `JACDAC_DATA_TX`/`JACDAC_DATA_RX`, changes the
  mode of TX around each frame, and holds the address of GPIOB_MODER for its plain-Python fallback.
- `jacdac_native.py` holds the addresses of SysTick, GPIOB_MODER and USART1. `send_bytes()` sends
  the bytes **and** the final break in one viper call: with the line idle for 63 µs in between,
  modules restarted (micropython-steami-lib#849).
- Before a frame, the bus reads what came, and waits at most 3 times 100 µs while bytes keep
  coming. It then sends, **even if the line is still busy**.
- Interrupts are off while a frame leaves, except for the client announce sent in the background:
  the REPL UART would lose bytes and `mpremote` would hang (micropython-steami-lib#784).

Read in microsoft/pxt-jacdac (commit 0fb1a4d6), the C code of the micro:bit:

- `jdlow.c` checks the CRC of what it receives and tries again by itself, after a random delay,
  when the line is taken. `hw.cpp` makes the breaks.
- `app.cpp` has a short queue of frames to send (the next ones are dropped when it is full) and one
  of frames received. Its queue takes a whole frame as it is, with the CRC it holds.
- The C code only gives the rhythm of the announces. The TypeScript code builds them.

## Contract

A port is a module with a function `crc16` and a class `Port`.

| Name | Role |
| --- | --- |
| `crc16(buf, start, end)` | CRC-16/CCITT-FALSE of `buf[start:end]`, with the fastest code of the target |
| `Port.start()` | Starts the line. Called once, before anything else |
| `Port.send(frame, background=False, force=False)` | Sends one whole frame, CRC included. The port adds the breaks. `False`: the line was not silent, nothing was sent |
| `Port.poll(buf)` | Copies the next valid frame to the start of `buf` and returns its length, 0 if there is none |
| `Port.busy()` | `True` while bytes that `poll()` has not taken yet have come from the line |
| `Port.device_id()` | The Jacdac id of the board: 8 bytes, always the same |
| `Port.background(callback, period_ms)` | Has `callback()` called about every `period_ms`, and returns `True`. `False` if the port cannot |

The contract is at the level of **frames**. A byte, a break or a pin never crosses it.

### Sending

- `send()` never raises because of the state of the line, and tells nothing about the delivery.
  Jacdac gives no such guarantee: only an acknowledged set or the answer to a get does.
- It returns `False` when the frame was **not** sent because the line was not silent. Anything else
  (`None` included) means sent. A refusal leaves the pins and the interrupts as they were.
- With `force=True` it sends without asking for silence, and never refuses. A port that never
  refuses ignores `force`.
- The bus tries a refused frame again 100 µs later. A refusal counts as one of its 10 tries to find
  the line free; when they are used up, it sends with `force=True`: a line that never rests must not
  hold a frame.
- It may return before the frame has left (queue of a C driver). The caller may change `frame` as
  soon as it returns.
- `background=True` marks a frame that must not hold up the rest of the board. On the STeaMi,
  the interrupt of the serial port then stays on, and no other (micropython-steami-lib#916: an
  interrupt that runs during a frame leaves a silence in it, and modules restart on 60 µs). The
  library gives it for its client announce and for what it writes again by itself to a module
  that restarted (an image of a strip is a frame of 248 bytes), and for nothing else: a frame
  sent by the event handler of a module, which also runs in the background, has `False`.
- A port that turns interrupts off for a frame turns them back on whatever happens, a Ctrl-C
  included: in MicroPython, the `try` right after the call that turns them off, and no test in
  its `finally` (a pending exception is raised at a jump of the bytecode).
- TX is released between two frames (open drain with a pull-up on the STeaMi).
- On the STeaMi (since 2026-12-28): `send()` watches the RX pin for `QUIET_US`, 100 µs, and refuses
  as soon as it is low. On a silent line it turns TX push-pull, asks for the start break, sends the
  bytes and releases the line **in the same native call** (`start()`), interrupts off as for the
  whole frame (background: all but the serial port). Python does nothing in between: at a jump of
  the bytecode, MicroPython runs a pending Ctrl-C and the scheduled callbacks, even with the
  interrupts off. A module leaves the line idle 46 µs (KittenBot, measured) to 89 µs (Jacdac
  specification) between its start pulse and its first byte; `poll()` has taken the byte of the
  pulse by then, and a count of the bytes waiting sees a free line. A first version did the look in
  `busy()`: Python then ran for so long before the start pulse that collisions did not drop (bench
  of 2026-12-28). With the look in the native call, a probe of 20000 frames per gap (60 and 89 µs)
  saw 0 and 1 collisions, against 24 and 29 without it (prototype). With `QUIET_US` at 0, or
  without native code (the simulator, a `.mpy` file of another firmware), `send()` does not look and
  never refuses.
- On the STeaMi: a start break, 73 µs of idle (60 to 89 by the Jacdac specification; a pause of
  45 µs in the code), the bytes at 1 Mbaud, then at once a final break of 12 µs. No
  restart was seen with 10 µs or less before the final break, some were with 63 µs.

### Receiving

- `poll()` only gives whole frames whose CRC is right, one per call, in the order of arrival, and
  writes nothing in `buf` after the frame.
- `buf` holds at least 252 bytes, the longest Jacdac frame: 12 bytes of header and 240 of packets.
  A longer frame is dropped.
- `poll()` never waits. It allocates nothing when no byte came, which is the usual case.
- The library calls it until it returns 0. A port returns 0 once it has given what had come at the
  first of these calls, so that a busy line cannot hold the program. If the library stops before
  the 0 (an error in a handler), the frames left are given by the next calls.
- `busy()` does not count the bytes of an unfinished frame that `poll()` already took: a cut frame
  must not delay the next one sent.
- The port may give back the frames it sent (a UART hears them) or not (a C driver). The library
  ignores them.

### Background

- The callback runs where Python code may allocate memory, never in a hard interrupt, and never
  inside itself. It may run in the middle of a call of the port made by the program: the library
  sees it and does not enter the port a second time.
- A call may be late or skipped. The library measures the time itself.
- A port that returns `False` leaves the reading of the line and the client announces, every
  500 ms, to the moments when the program uses the library. The library does not do this yet: it
  comes with the first port that needs it.

## Decisions

**The library computes the CRC of what it sends, the port checks the CRC of what it receives.** The
library needs the CRC of a set, because the acknowledgement carries it. The C driver of the
micro:bit sends a whole frame as it is, and drops the bad ones before they reach Python. Computing
it in the port on both sides would need `send()` to give it back. As the fastest `crc16` depends on
the target (viper, C), the port supplies the function.

**The port deals with the line, the bus with the answers.** Trying again after a collision needs
delays of some 100 µs, out of reach of Python, and the C driver does it already. The bus only sends
again a get or a set left without an answer (3 tries, as today), and a frame the port refused. The
port of the STeaMi does not detect collisions. Since 2026-12-28 it avoids the most likely one, a
frame started while a module sends or is about to (see "Sending").

**A line that stays busy does not stop a frame on the STeaMi.** The bus keeps its short wait, with
`busy()` and the refusals of `send()`, then forces the frame. A port may do better and hold or drop
a forced frame. The C driver of the micro:bit can always answer `False` to `busy()` and never refuse.
The Arduino library has the same function as `busy()`, `JacdacPort::receiving()`. An event handler
cannot read the frames that wait: `busy()` stays `True` there until the frame is forced.

**The look at the line is in `send()`, not in `busy()`.** Only the port can join the look and the
start of the frame with nothing in between.

**`poll(buf)` fills a buffer of the caller**, as `readinto()` does. Set aside:

- returning a `bytes` object: one allocation per frame, and a C driver would have to make it;
- returning a `memoryview`: also an object per frame, over bytes the port may overwrite;
- calling a function for each frame: it would run in a context the port chooses.

**`background` is an argument of `send()`**, not a state of the port. A flag set by the port around
the callback would also cover the frames sent by the event handlers, which turn interrupts off
today.

**`crc16` is a function of the module, not a method.** `pack_frame()` is a function too and needs it
without a bus, and a port can hand over its viper or C function as it is.

## Fit for the other targets

Read in their code or documentation only, nothing was run.

| | STeaMi | Pico | micro:bit V2 |
| --- | --- | --- | --- |
| Works on | bytes | bytes | frames, in C |
| `crc16` | viper | viper | C, or Python |
| Collisions | not detected; `send()` refuses on a line not silent for 100 µs | up to its port | tried again in C |
| `busy()` | bytes waiting | bytes waiting | always `False` |

The micro:bit needs a firmware built with this C code. Its functions called from TypeScript do not
fit: `__physGetPacket()` cuts a frame into packets, and the CRC is not computed again. The C module
of a port has to read and fill the queues of whole frames.

## Tests

- `tests/fake_machine/jacdac_port.py`: a port that works on frames, plugged on the simulated line
  of `jacdac_line.py` with its modules. Like a C driver, it does not give back what it sends.
- `tests/test_jacdac_port_contract_mock.py`: the contract, run on each port of its table `PORTS`.
  The port of the STeaMi joins it in step 2.
- Not checked on the PC: the timing of the breaks, and the memory `poll()` allocates. Both are
  measured on a board in step 2. Nor the look of `send()` at the real line: the fake line of
  `tests/test_jacdac_quiet_mock.py` only says when a module pulls it low.

## Steps

1. This document and the fake port. `lib/` does not change.
2. `jacdac_port_stm32wb.py` takes the hardware out of `jacdac.py`, over `jacdac_byteport.py`, the
   base of the ports that work byte by byte (CRC in Python, cutting into frames).
   `jacdac_native.py` stays the only file with viper code: the simulator leaves it out, and its
   build fails if another file has some. The emulator of `tests/jacdac_emulator/` borrows functions
   of `jacdac.py` that move, and counts the bad CRCs: it stays below the contract, on the bytes, and
   takes them from the new files, with the same timing. The size limit covers these four files together: 10752
   bytes of `.mpy` (8704 until 2026-12-27, 10240 until 2026-12-28, raised by the maintainer).
3. The port is chosen when the library loads, from `sys.platform`, with the one of the STeaMi as
   the default: the simulator says `webassembly` and runs that port. Each target gets its own mip
   package file. The scenario suite takes the tested board's settings as options. Issue:
   https://github.com/steamicc/micropython-steami-lib/issues/903.

## Choice of the port

`jacdac.py` holds a table `_PORTS`, from `sys.platform` to the name of a port, and imports
`jacdac_port_<name>`. A platform that is not in the table gets `stm32wb`. The table is empty until
another board has its port. Set aside:

- trying `jacdac_port_<platform>` and falling back on an `ImportError`: no table, but one more
  search in the file system at each start on the STeaMi, and an import that fails inside a port
  would be taken for a port that does not exist;
- one file name for every port, and a package that puts the right one there: nothing to choose on
  the board, but the sources mounted from a clone would no longer run as they are.

`sys.platform` names the MicroPython port, not the board: every STM32 board says `pyboard`. Two
boards of the same MicroPython port with another wiring would need a finer choice, for example
`sys.implementation._machine`. Neither the Pico nor the micro:bit V2 is in that case.

## The micro:bit V2

`jacdac_port_microbit.py` is written over `_jacdac`, a C module that the official firmware does not
have: `jdlow.c` and `hw.cpp` of pxt-jacdac with queues of whole frames (16 received, 4 sent). The
library is frozen in that firmware, which loads no `.mpy` file: this port has no mip package.

Measured on a micro:bit V2 with a trial firmware, without any module, 500 frames of 20 bytes, by the
timer of the chip:

| | MicroPython | MakeCode, seen by a STeaMi on 2026-12-23 |
| --- | --- | --- |
| Start break | 12.3 us | 15 to 16 us |
| Silence before the bytes | 53.2 us | 52 us |
| Silence before the final break | 11.1 us on average | 10.3 us |

The two were not measured in the same way. About 3 % of the frames had more than 12 us before the
final break, up to 24 us: something holds the interrupt, not found yet.

- `background()` uses `microbit.run_every()`, which stops for good when its function raises: the
  port catches the error and prints it.
- The callback stops when `main.py` ends: no more announce, and the modules act as if no board
  were there.
- **Not checked yet:** receiving, and any real module.

## Adding a board

1. `jacdac_port_<name>.py`: `crc16` and `Port`, over `BytePort` for a port that works byte by byte.
   Add it to `PORTS` in `tests/test_jacdac_port_contract_mock.py`.
2. Its line in `_PORTS`, with the value `sys.platform` has **on the board**.
3. `lib/jacdac/package-<name>.json`: the modules, `jacdac.mpy`, this port, and `jacdac_byteport` or
   a native file only if the port imports it. A mock test checks the names and the addresses. A pupil installs it with
   `mpremote mip install github:steamicc/micropython-steami-lib/lib/jacdac/package-<name>.json`.
4. Native code goes in its own file, `jacdac_native_<name>.py`, with its architecture in `NATIVE` of
   `scripts/build_library_mpy.py`. **The simulator of the editor only leaves out
   `jacdac_native.py`**: its build fails on any other file with viper, so the list `NON_LIVRES` of
   `apps/editor/scripts/simulateur.mjs` in steamicc/micropython-steami-editor changes first. The
   mock test that allows native code in one file only changes too.
5. The scenarios, then the real modules: see "Testing another board" in
   `tests/jacdac_emulator/README.md`.

