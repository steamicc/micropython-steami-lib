# Jacdac modules for students, in MicroPython and Arduino — design

Status: draft, 2026-12-15, updated 2026-12-16 (design review). Issue: https://github.com/steamicc/micropython-steami-lib/issues/770.

Since 2026-12-26 the hardware of the MicroPython library is in `jacdac_port_stm32wb.py`, over
`jacdac_byteport.py`: see [Jacdac ports](2026-12-26-jacdac-port-design.md) for the files that every
program needs, the fallback of the native code and the size limit, which replace those given here.

## Intent

The STeaMi board has a Jacdac connector (J5 and J6 on V1b and V1c), but nothing in the
libraries speaks the Jacdac protocol: the wiki only shows a raw UART echo, and the Vittascience
editor has no Jacdac block. KittenBot sells two Jacdac kits (A and B) that schools can buy: small
modules (buttons, knob, slider, light, LEDs, servo…) that clip on with one cable and need no wiring
or soldering. The aim is that a student plugs a kit module into the STeaMi and uses it from blocks
or from a few lines of code, as easily as the board's own sensors.

Who uses it: students, through the Vittascience blocks and the wiki pages; teachers, through the
same pages. The library API is therefore designed for blocks first: one object per physical module,
named after the module, with a handful of obvious methods.

Bench tests on a V1c (2026-12-15, traces in `~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/`)
talked to a KittenBot light sensor and a Jacdac RGB ring (Microsoft Research JM RGB-Ring 67), from
MicroPython (firmware v0.72.2) and from Arduino. They fixed the physical layer described under
Constraints.

## Goals

- One class per module of the KittenBot kit A: Keycap Button, Rotary Button, Slider, Light Sensor,
  Magnet Sensor, RGB Ring. The Hub needs no class (it is passive).
- Then, in a second phase, one class per module of kit B: Haptic (vibration motor), Accelerometer,
  Relay, Env Sensor (temperature and humidity), RGB Strip, Servo, Ultrasonic (distance), Power.
- The same API in MicroPython and Arduino (snake_case ↔ camelCase), as for the rest of the two
  libraries.
- Creating an object finds the module by itself: the first module of that kind on the bus. Nothing
  to configure, no identifier to copy.
- Button presses are remembered until the program reads them (`was_pressed()`), even if the
  program was busy or asleep when the press happened.
- Listening to the bus happens in the background, invisible to the student.
- A module the library does not know (another maker, a future KittenBot module) is still reachable
  through classes per Jacdac service, used internally by the module classes.
- Samples in micropython-steami-sample and arduino-steami-sample, a `main-vittascience.py` per
  sample so that the blocks can be generated, then blocks, then wiki pages.

## Non-goals

- Being a Jacdac server: the STeaMi does not expose its own sensors as Jacdac services.
- The full Jacdac client stack: roles, role manager, device naming, firmware updates of modules,
  bridges to MakeCode or to the Jacdac web dashboard.
- The rest of the KittenBot catalogue (keyboards, AW Agent, NanoScript, Grape:bit, arcade shield).
  The service classes leave a door open, nothing more.
- Several STeaMi boards on the same Jacdac bus.
- V1a: its Jacdac connector and wiring are to be confirmed from the schematics, so V1a is not
  tested. V1b is "best effort" like everything else in the libraries.

## Anti-goals

These would make the project a failure even if it works:

- A student program becomes slow or jerky because of the background listening (screen animation,
  buttons, radio). Measured on the board and reported in the pull request against two thresholds
  (maintainer's decision, 2026-12-16): the background listening takes under 5 % of the CPU time
  with 6 modules on the bus, and a reference screen animation keeps its frame rate within 10 %,
  with and without Jacdac.
- The Jacdac code costs RAM to a program that uses a single module. The package is not frozen
  and is shipped precompiled (see Distribution): a program only loads the bus and the modules it
  uses.
- A module draws more current than the connector gives and the board resets or browns out (see the
  power constraint). The default settings must be safe with a kit module plugged straight in.
- A program hangs because a module is missing or unplugged mid-run. Reads give "no value", actions
  do nothing, one coded message is printed, and the program goes on. The one written exception is
  `choose()`, which waits for a gesture on purpose (see Several identical modules).
- The two languages drift apart: different names, different defaults, different behaviour on a
  missing module.
- The RGB LEDs are left on at full brightness by default (they are blinding at close range).

## Constraints

### Hardware (from the V1c schematic, indice C, pages 5 and 14; V1b to be checked release by release)

- The single data line goes to USART1 of the STM32WB55: TX on PB6 and RX on PB7 (nets `UART2_TX`
  and `UART2_RX`), both through 0 Ω (R48, R49), then R47 (220 Ω), FB2 and C42 (33 pF) to J5 and J6.
  The board receives everything it sends.
- The connector is powered by `5V_JD_PWR@100mA` (page 5): an AP3015A boost converter (U22) fed
  by the 3.3 V rail, with `SHDN` tied to `VIN`, so it is always on and not controlled by the MCU,
  followed by a Schottky diode (D25). There is no current limiter and no switch: the board cannot
  cut the bus power. One RGB ring at full white can draw several hundred mA: the library must cap
  the LED current (Jacdac LED services have a `max_power` register, 200 mA by default, which is
  too much). Kit B's Power module is the way to feed servos, relays and strips; the wiki must say
  so.
- MicroPython names the pins `JACDAC_DATA_TX` and `JACDAC_DATA_RX`; `UART(1)` is USART1.
- V1b (maintainer's decision, 2026-12-16): the data line and `5V_JD_PWR` are checked on the
  indice B1 schematic, then the light sensor and the ring are tried on one of the bench V1b before
  the first release. V1b stays best effort if something differs.

### Physical layer (measured on the bench)

- 1 Mbaud, 8N1, idle high. Each frame: a break of about 11 µs, 50 to 189 µs of idle, the bytes,
  then a **final break of 12 µs**. Without the final break, the RGB ring (an STM32 module running
  jacdac-stm32x0) ignores every frame: its receiver ends a frame on the framing error that the
  break causes. The Padauk-based light sensor relies on the size field and answered without it.
- **Pauses inside a frame (2026-12-23, issue #845).** `sleep_us()` is wrong with interrupts off:
  `sleep_us(60)` lasted about 2 µs, and about 121 µs with the firmware of micropython-steami#93.
  `time.ticks_cpu()` cannot replace it: its counter was found stopped on the bench. `pause()` in
  `jacdac_native.py` counts SysTick cycles, within about 1 µs with both firmwares. It also makes
  the final break, by turning PB6 from the UART to a low output for 12 µs: `Pin` calls alone last
  longer than that. The plain-Python fallback does not wait: its two register accesses are about
  13 µs apart.
- **Client announce (2026-12-23, issue #847).** A module that hears no announce with the client
  flag for about 2 s acts as if no brain were connected: slow status LED, and more restarts (Rotary
  Button on a V1b: 21 in 130 s without it, 1 in 174 s with it; 0 in 60 s on a micro:bit). The
  background callback sends one every 500 ms, never inside another frame nor while an answer is
  awaited. An announce without any service (another brain, or the board's own echo) is not listed
  as a device.
  Unlike the other frames, the announce cannot be sent with every interrupt off: the first version
  cut them, the serial port (LPUART1, no FIFO) lost bytes, and file transfers over `mpremote` hung.
  It went out with interrupts on until 2026-12-27; see "Silence inside a frame" below.
- **Idle time before the final break (2026-12-23, issue #849).** The line stayed idle 63 µs between
  the last byte and the final break, the time of the Python calls in between (10 µs on a micro:bit,
  almost none in the Arduino library). Slider 73f2 restarted about every second or third client
  announce because of it: 5 to 9 restarts in 17 announces with 63 µs, none with 0 or 10 µs, same
  board and wiring. `send_bytes()` in `jacdac_native.py` now sends the bytes and the final break in
  one call. The plain-Python fallback keeps a long idle time. Not explained: with 63 µs, the Slider
  did not restart when a micro:bit adapter powered it.
- **Silence inside a frame (2026-12-27, issue #916).** Real modules restart when the line stays
  idle 60 µs inside a frame, between two bytes or before the final break. Measured with 120
  announce frames in 60 s and a silence added on purpose: nothing with 20 µs (nor with 40 µs before
  the final break); with 60 µs before the last byte, Slider 73f2 restarted 56 times, light sensor
  e031 53 times, Rotary Button f096 43 times, Haptic 3d6a 29 times; with 60 µs before byte 10 of
  20, Rotary Button f096 20 times and Slider 73f2 7 times. A frame sent with interrupts on holds
  such a silence whenever an interrupt runs meanwhile: under a load of interrupts (150 µs every
  millisecond), the emulator, which samples the line at 4 MHz, saw 108 background frames out of
  300 with more than 80 µs between two bytes, 28 with a late start and 17 with a late final break,
  and none in 300 foreground frames. A background frame now goes out with every interrupt of the
  NVIC off but the one of the serial port (`irqs()` in `jacdac_native.py`;
  SysTick is not in the NVIC and goes on): the same 300 frames are clean, and a 40 KB file sent
  over the serial port during 50 background frames per second arrives whole (it does not with
  every interrupt off). On the real modules, under that load and 10 background frames per second
  for 60 s, twice: Slider 73f2 restarted 6 and 9 times before, 1 and 4 times after (2 to 4 times
  without the load or from the foreground); light sensor e031 3 and 3 times, then never.
  Tried and dropped: the final break sent by the UART itself (`RQR.SBKRQ` stored next to the last
  byte). The modules answer such a break of 10 µs as they do the one of 12 µs, but it only removes
  the late final break, not the silences between bytes.
  Nothing may skip what turns the interrupts back on. MicroPython raises a pending Ctrl-C, and
  runs the scheduled callbacks, at a jump of the bytecode: `Port.send()` has no test between
  `disable_irq()` and its `try`, nor in a `finally` (hence its two branches and `_frame()`). With
  a test in the `finally`, 30 Ctrl-C sent while a program sent background frames left the
  interrupts off 23 times and hung the board 3 times; without, 60 Ctrl-C during background
  frames and 60 during foreground frames, none did.
  A firmware that cannot load the native code (J03) keeps the interrupts on during a background
  frame, as before: its frames hold long silences anyway, and the base files of the library
  have a size budget.
- **Time between two frames (2026-12-27, issue #917).** Nothing kept two frames apart: two
  commands in a row, a question right after a reply, or the client announce right after a
  foreground frame started a few hundred microseconds after the frame before. Pairs of frames
  on real modules, the second one started a set time after the end of the first: with 60 to
  300 µs, Slider 73f2 restarted 6 to 47 times in 120 pairs and Rotary Button f096 up to 30
  times; with 1 ms, Slider 73f2 never did. MakeCode waits 87 to 214 µs before a frame
  (`jd_random_around(150)` in `jdlow.c`), inside that range: not copied. `Bus._write()` now
  waits until 1 ms has passed since the end of the last frame the board sent. A frame read
  from a module does not start the wait (issue #924): in Arduino, waiting 0.3 to 2 ms after
  a frame of the Haptic of the kit B made it restart three times more, and the two libraries
  keep the same rule; in MicroPython the kit B counts the same with either rule (29 to 45
  Haptic restarts in 5 minutes of reads). Modules answer a question about 1.8 ms after it. After the
  wait it looks at the line again, a module may have started a frame meanwhile, ten times at
  most: a line that never rests does not hold a frame for more than about 10 ms. The bus is
  marked busy from the first look, so the background callback cannot put its announce
  between the last look and the frame.
- TX must be **open drain while idle** (with pull-up), push-pull only while sending, and back to
  open drain once the transmission-complete flag is set. A push-pull TX at rest holds the line and
  nothing is received.
- Before sending, the line must be idle (no frame being received); on a collision, back off and
  retry, as Jacdac devices do.

### Protocol (Jacdac specification, cloned in the session scratchpad from microsoft/jacdac)

- Frame: crc16 (LE), size, flags (0x01 command, 0x02 ack requested, 0x04 identifier is a service
  class), device id (8 bytes), then packets: service size, service index, command (u16 LE),
  payload, padded to 4 bytes. CRC-16-CCITT (poly 0x1021, init 0xFFFF) over bytes 2 to 12 + size.
- Announce: service 0, command 0x0000, payload = flags (u16), packet count, reserved byte, then
  the service classes (u32 each). Devices announce about every 500 ms.
- Registers: get = 0x1000 | reg, set = 0x2000 | reg; the device answers a get with a report
  (command flag cleared). ACK: service index 0x3F.
- Events: command = 0x8000 | (counter & 0x7F) << 8 | code. Devices repeat an event; the counter
  tells repeats apart.
- Product identifier: control service register 0x181. KittenBot identifiers are in
  `devices/kittenbot/*.json` of microsoft/jacdac (for example Light Sensor 973683863 and
  1017391393, RGB Ring 924243657).

### Platforms

- **MicroPython**: firmware from the `micropython-steami` fork, frozen packages, ~192 KB of SRAM
  shared with BLE. `UART(1, 1000000, rxbuf=4096)` receives reliably at 1 Mbaud (interrupt-driven
  ring buffer). A CRC in plain Python costs about 2 ms per frame; viper brings it well under.
  The firmware (568,020 bytes in a 560 KB region, measured 2026-12-16) leaves 5.4 KB before the
  `/flash` filesystem: freezing one more package would mean shrinking `/flash`. The firmware loads
  `.mpy` files, native code (viper) included (`MICROPY_PERSISTENT_CODE_LOAD`, `MICROPY_EMIT_THUMB`).
- **Arduino**: the core (STM32duino 3.1.0 pinned in `outils.json`) runs at 32 MHz. Its
  interrupt-driven `Uart` reception loses bytes at 1 Mbaud. The bench sketch used register polling
  with interrupts off; the library needs DMA reception (circular) and register-level sending. The
  DMA channel must not clash with those already used (SAI for the microphone, SPI for the screen).
- Library conventions: one package per directory under `lib/` with `manifest.py`, `README.md` and
  `examples/`; mock tests (MicroPython) and native tests (Arduino) are mandatory; drivers do not
  print, the board layer prints coded messages (`[STeaMi] <who>: <detail> (Exx)`).
- The MicroPython package is **not frozen** in the firmware, for good (maintainer's decision,
  2026-12-16): it carries a `.not-frozen` marker (`tests/test_frozen_manifest.py`), is shipped
  precompiled as `.mpy` files (see Distribution) and is copied to `/flash` with the program. It
  disappears at every firmware flash (the DAPLink erases the whole flash).
- Drivers are self-contained (CONTRIBUTING.md: no cross-driver dependency): the `jacdac` package
  does not import `steami`.
- The Vittascience editor already has a way to copy Python libraries to the board when a program
  imports them (`LIBRARIES_PATH` in the common code of the interfaces repo, list shared by the
  STM32 boards). It copies single `.py` files as text to the root of `/flash`, picked by `import`
  regexes, and only when missing or changed. It also has a binary upload path
  (`uploadBinaryToFS`, used for images) that is not wired to libraries; its `.mpy` branch,
  inherited from upstream, has never been used and expects packages (`<name>/__init__.mpy`).
- The wiki's "Essayer sur la carte" button runs a program in RAM through the raw REPL and writes
  extra flat files to `/ram` (32 KB). Its remark plugin reads `.py` files only, as text, caps them
  at 24,576 bytes, and removes the button from examples that import a `.not-frozen` driver.
- Cross-repo delivery goes upstream to downstream: libraries, then firmware pin, then samples, then
  blocks, then wiki once the version is pinned.

## Approaches

Three were considered; the maintainer picked the first (2026-12-15).

1. **The protocol written twice: Python for MicroPython, C++ for Arduino (picked).** A `jacdac`
   package in each library, with the bus layer, the service classes and the module classes. On
   MicroPython, the UART ring buffer is decoded at each API call and in the background; the CRC is
   in viper. On Arduino, DMA reception and register sending. Pros: already proven on the bench; no
   change to the firmware fork; follows the structure and the parity rule of both libraries. Cons:
   the protocol is written twice; the MicroPython CPU load has to be watched when several sensors
   stream.
2. **One C core shared by both languages**, compiled as a C module in the `micropython-steami` fork
   and included as is in the Arduino library, with service and module layers in Python and C++.
   Pros: one implementation, no performance worry. Cons: changes to the fork, its build and its CI;
   every fix needs a new firmware; breaks "one driver = one folder". Kept as a fallback if the CPU
   load of option 1 becomes a problem: the student API would not change.
3. **Port jacdac-c, Microsoft's full stack.** Rejected: it is built to run alone (its own
   scheduler, timers, server roles); fitting it into MicroPython and STM32duino would cost far more
   than students need.

## Decisions

### Three layers

The layers use inheritance for "is a" and composition for "has a" (maintainer's decision,
2026-12-16):

- every service class inherits from a `Service` base, bound to one device and one service index;
- every module class inherits from a `Module` base, which finds the device, binds the services,
  provides `identify()` and handles the missing module;
- a module **has** its services: it holds one service object per Jacdac service of the module,
  and each of its methods delegates to one of them in one line. A module does not inherit from a
  service class, not even when it has a single service, so that every module is built the same way.

```python
class EnvSensor(Module):
    _SERVICES = (TemperatureService, HumidityService)

    def temperature(self):
        return self._services[0].temperature()

    def humidity(self):
        return self._services[1].humidity()
```

Inheriting from both `TemperatureService` and `HumidityService` was rejected: both derive from
`Service`, so they would share one service index although the two services have different indexes
on the same device (a diamond in C++), and inheriting from one only would make the other a
second-class part of the module. Service names their reading after the quantity
(`temperature()`, `humidity()`, `position()`), not `read()`, so that module methods can keep the
same names.


1. **Bus** (`jacdac.bus` / `JacdacBus`): one shared instance. Owns the UART, sends frames (break,
   gap, bytes, final break, pin modes), decodes received frames, keeps the table of devices seen in
   announces (device id, service classes, last seen time, restart counter), routes reports and
   events to the waiting objects, retries gets and acked sets.
2. **Services** (`jacdac.services`): one small class per Jacdac service used by the kits (button,
   rotary encoder, potentiometer, light level, magnetic field level, LED; then vibration motor,
   accelerometer, relay, temperature, humidity, LED strip, servo, distance, power). Each one knows
   its service class, its registers and the encoding of their values. They are internal: not shown
   in the blocks nor in the student pages, but documented in the README for advanced users and
   unknown modules.
3. **Modules** (`jacdac.<Module>` / `Jacdac<Module>`): the student API, one class per kit module,
   built from one or more service objects on the same device.

### Naming

Library names are in English, like the rest of both libraries; the blocks and the wiki show French
labels. MicroPython: `from jacdac import RgbRing`. Arduino: `#include <SteamiJacdac.h>` and
`JacdacRgbRing ring;`: the MicroPython names below with the `Jacdac` prefix. This is the one
exception to the `Steami` prefix of the Arduino library (maintainer's decision, 2026-12-16):
`SteamiJacdacRgbRing` was too long for students, and "Jacdac" already says that the object is an
external module, not a part of the board. Internal classes follow the same rule (`JacdacBus`,
`JacdacModule`, `JacdacTemperatureService`).

| Kit | Module | Class | Services |
| --- | --- | --- | --- |
| A | Keycap Button | `KeycapButton` | button |
| A | Rotary Button | `RotaryButton` | rotary encoder + button |
| A | Slider | `Slider` | potentiometer |
| A | Light Sensor | `LightSensor` | light level |
| A | Magnet Sensor | `MagnetSensor` | magnetic field level |
| A | RGB Ring | `RgbRing` | LED |
| B | Haptic Output | `Haptic` | vibration motor |
| B | Accelerometer | `Accelerometer` (distinct from `steami.Accelerometer`) | accelerometer |
| B | Relay | `Relay` | relay |
| B | Env Sensor | `EnvSensor` | temperature + humidity |
| B | RGB Strip | `RgbStrip` | LED strip |
| B | Servo | `Servo` | servo |
| B | Ultrasonic Sensor | `UltrasonicSensor` | distance |
| B | Power | `PowerModule` | power |
| Climate Action Kit | Moisture Sensor | `MoistureSensor` | soil moisture |
| Climate Action Kit | Solar Sensor | `SolarSensor` | light level |
| Climate Action Kit | Sonar Sensor | `SonarSensor` | distance |
| Climate Action Kit | Line Sensor | `LineSensor` | reflected light, three times |
| Climate Action Kit | Dial Button | `RotaryButton` | button + rotary encoder |
| Climate Action Kit | Touch Sensor | `KeycapButton` | button |
| Climate Action Kit | LED Lights | `RgbRing` | LED |

### Discovery

Everything rests on the announces each module sends about every 500 ms: its device id, its list of
services and its restart counter.

- **Device table.** The bus keeps, in the background, a table of every device seen: services,
  restart counter, time of the last announce.
- **Fast start.** On the first call, the board broadcasts the control `services` command, which
  the specification gives as an announce request, so that every module announces at once instead
  of within the next 500 ms. To be checked on the bench (first bench task); if modules ignore it,
  the first call waits one announce period (~600 ms) instead.
- **Gone.** A device with no announce for about 2 s is removed from the table. Its objects behave
  as for a missing module (below) and bind again by themselves when it comes back.
- **Replaced.** An object whose module is gone takes a free module of the same kind (see Binding
  a module): if a student swaps a ring for another one, the object binds to the new one. For a
  student, "the ring" is the one plugged in.
- **Restarted.** The restart counter (`flags & 0x0F`) starts at 1 and only goes up to 15; if it
  goes down, the device restarted, and the library writes again the settings it had written
  (brightness, LED current cap, streaming).
- **Written again in the background (2026-12-27, issue #940).** Real modules restart several
  times a minute, and a program that fills a ring once then never calls it again left it dark.
  The bus keeps, per device and service, the last payload of the commands a service class lists
  in `_AGAIN`, in the order of that list: data, no driver object (nothing tells that an object
  is dropped). `LedService`: brightness, cap, then pixels; `LedStripService`: length,
  brightness, cap, then the light program; `ServoService`: angle, then power; the sensors that
  sleep: intensity. A relay and a vibration motor list nothing, and never will: closing a
  contact or vibrating long after the program asked, maybe once it is over, is the dangerous
  case. When the announce of a restart, or of a device that had gone, is read, every slot of the
  device is due. The background callback then sends one frame per tick, the lowest slot due,
  when it sends no announce and nothing is awaited; never with the acknowledgement flag, since
  nothing may wait in the background. Rules:
  - a set of the program that the module acknowledges takes its slot off those due, so the call
    that configures a module again leaves nothing to the background, and a new image or angle
    is never followed by the old one (the frame is built from the slot when it leaves);
  - a set of the program that is not acknowledged after its tries makes every slot due again,
    50 ms later, restart or not (second round of fixes, 2026-12-27): a ring deaf during
    `fill()` is not left dark, and a replay that had sent the cap before the call leaves no
    hole. This neither waits for the 2 s below nor starts them, so the replay that follows
    the announce of the restart is not put off by it. It does not shorten them either (third
    round, 2026-12-27): the entry keeps the time of the set not acknowledged apart from the
    wait of the restarts, so a restart read after it is replayed 2 s after the last frame
    replayed for a restart, and one that already waits keeps its time. Not for a list that begins with `None`
    (the servo): there the slot is emptied, and since the power never leaves without the
    angle, the bus never switches an output on with an angle that the module did not
    acknowledge. The remaining risk is a replayed angle frame lost on the line while the
    power frame arrives;
  - a replay begins 50 ms at the earliest after the announce of the restart was read (a module
    may not listen right after it), and 2 s after the last frame replayed for a restart. A
    module that restarts within the 2 s, even in the middle of a replay, gets the whole of it
    later, from the first slot: a plug that bounces does not leave a ring dark, and no tail
    goes alone. The entry keeps the time the wait counts from and its length, never a time to
    come: `ticks_diff()` only takes ticks, and a sum past the wrap is not one;
  - three replays in a row at most for a (device, service), those of a set not acknowledged
    included; the count starts again only when a set of the program is acknowledged and the
    whole list is: no slot with a payload still due, none that the program wrote last
    without an acknowledgement (a bit per slot, which a frame of the background does not
    clear), and a payload in every slot after the `None` (the image; the angle and the
    power). A ring that acknowledges its settings and never its image thus stops after
    three. After three, the slots due are dropped and the next call of the
    object writes. A module that restarts because of these frames (a strip without the Power
    module) stops after three tries, also once the program is over, and also when the program
    goes on calling without an answer;
  - a command listed after the `None` of `_AGAIN` leaves only if the command before it in the
    list has a payload: no pixels without the cap, no power without the angle;
  - before each frame, the device must be on the bus with the class of the service at that
    index; otherwise the entry is dropped. A set to a service whose device is gone, or has
    another class at that index, is kept if an entry exists and is not sent: the brightness
    asked while a ring is away is the one replayed. A device that restarted since the service
    was made is written to, as before: the sharing of the LED budget reaches a ring whose
    object made no call since its restart;
  - a new image or angle asked while the module is away empties the slot right after the `None`
    of `_AGAIN` (image, angle), not the settings, and not the power of a servo, which goes back
    after each angle. `release()` drops the whole entry and the service of the object keeps
    nothing more (the cap that the sharing still writes to a released ring is not kept). An
    object that goes to another module drops all that is kept for the first one, and so does
    the sharing of the LED budget for a ring that is gone, whose cap would be stale;
  - the key is the device and the service index, not the object: two objects on one service
    leave one entry, and a module plugged in the place of another gets nothing unasked. An
    object dropped without `release()` leaves its entry: nothing tells the bus. The bus also
    keeps, by the same key, the object that asked its image or angle last (`Module._ask()`):
    another object of that service forgets its own at its next configuration, so that it does
    not write a stale image or angle back in the foreground. The brightness a ring or a
    strip object writes when it configures is the one of the entry (`Service._was()`), asked
    last by either object, and its own only when nothing is kept;
  - known limit: two restarts between two announces of a module are seen as one.
  The call that follows a restart still writes everything, acknowledged: it cannot know that
  the background frames arrived. To be checked on the bench: whether a module takes a write
  50 ms after its first announce, and the restarts counted with and without these frames. A
  replayed frame that is lost is not seen: the frames after it still leave (pixels after a cap
  that did not arrive), until the next call of the object.
- **Names.** `jacdac.devices()` reads the product identifier (control register 0x181) of each
  device once, caches it, and prints the module names ("RGB Ring", "Slider"…) from a small table
  built from `devices/kittenbot/*.json`; unknown identifiers are printed as numbers with their
  services.

### Finding a module

- A module class matches a device by its **set of services** (Rotary Button = rotary encoder and
  button on the same device; Keycap Button = a device with a button and no rotary encoder). This
  covers every kit module without an extra read, and also works for the non-KittenBot RGB ring of
  the bench. The product identifier is read only to name the modules in a listing
  (`jacdac.devices()` prints "RGB Ring", "Light Sensor"…) and for diagnostics.
- `identify()` on every module class sends the control `identify` command (the module blinks its
  status LED, if it has one: to be checked on each kit module), so that a student can tell two
  identical modules apart.
- Creating an object touches no hardware, as in the `steami` package. The first call starts the
  bus if needed (see Discovery) and binds to the module.

### Binding a module

The student code does not handle discovery: every public method starts with `self._bind()`, the
single place where discovery, unplugging, replacement and restarts are handled.

```python
from jacdac import RgbRing, Slider

ring = RgbRing()
slider = Slider()

while True:
    if slider.is_connected():
        ring.fill((0, 0, slider.position() * 255 // 100))
    else:
        ring.clear()
```

Most programs do not even need `is_connected()`: without the module, `position()` returns `nan`
and `fill()` does nothing. `is_connected()` is for the student who wants to react to plugging and
unplugging, and becomes a "module connected?" block.

```python
class Module:
    _SERVICES = ()                       # service classes the module must have

    def _bind(self):
        bus = get_bus()                  # starts the bus on the first call
        bus.poll()                       # drains the UART buffer, updates the table
        dev = bus.claim(self)            # my device if still there, else a free one, else None
        if dev is None:
            ...                          # missing: message once, return False
        if dev.id != self._device or dev.restarts < self._restarts:
            ...                          # attach the services, self._configure()
        self._restarts = dev.restarts
        return True

    def is_connected(self):
        return self._bind()


class Slider(Module):
    _SERVICES = (PotentiometerService,)

    def position(self):
        return self._services[0].position() if self._bind() else NAN
```

Rules:

- **One wait only.** The discovery wait (fast start, or ~600 ms at most) happens once, right after
  the bus starts. Afterwards a missing module is seen at once from the table, so a student loop
  with an unplugged module does not slow down.
- **Cheap when nothing changed:** draining the buffer and a dictionary lookup.
- **Events follow the module.** The bus files events by (device, service index); on every new
  binding, `attach()` moves the subscription, so remembered presses follow the bound module.
- Subclasses only declare their services, a `_configure()` when they have settings to write, and
  one-line methods.
- `wait_connected(timeout)` and a "wait until the module is connected" block are left for later,
  if a sample needs them.

### Several identical modules

The bus is one shared line: the board does not know on which connector, nor where in the chain, a
module sits. It only knows its device id, unique and set in the factory.

- **Object number.** `RgbRing()` is `RgbRing(0)`; `RgbRing(1)` is a second ring. Two objects
  created with the same number are the same module.
- **First choice.** Modules of the same kind are sorted by device id; object n takes the n-th. With
  the same modules, every object finds the same module from one run to the next, whatever the cable
  or the connector.
- **Durable binding.** Once bound, an object keeps its module as long as it answers; it does not
  follow the sort. Unplugging ring 0 does not make object 1 jump to another ring.
- **Lost module.** An object whose module is gone takes a module of the same kind that **no other
  object holds**; if there is none, it is missing. Plugging the same ring back gives it back, a new
  ring replaces it. The bus keeps the list of who holds what.
- **One object, two modules.** A program with a single `EnvSensor()` and two Env Sensors on the
  bus reads the one with the smallest device id, always the same; the other is not read. If it is
  unplugged, the object moves to the other one. To read both, the student creates `EnvSensor(0)`
  and `EnvSensor(1)`.
- **Telling the student (designer's call).** When an object binds while other modules of its kind
  are on the bus, and when it moves from one module to another, it prints one console line, for
  example `[STeaMi] Env sensor: 2 on the bus, using 943aa903…; EnvSensor(1) for the other (J02)`.
  The screen output of the program does not change.
- **Choosing by pressing (maintainer's decision, 2026-12-16).** For modules a student acts on,
  `choose(label)` binds an object to the module the student touches:

  ```python
  left = KeycapButton.choose("Appuie sur le bouton gauche")
  right = KeycapButton.choose("Appuie sur le bouton droit")
  ```

  `choose()` prints the instruction, waits for an action on a module of that kind that nobody holds
  yet (a press for the Keycap Button and the Rotary Button, a turn for the Rotary Button, a move
  for the Slider), then binds to it durably. It always waits, even when only one free module is
  present, so that a program behaves the same in every case. In blocks: "left button ← the button
  I press". Sensors cannot be designated this way: they keep object numbers and `identify()`.
  The link between an action and a physical button comes from a gesture, so it survives modules
  being swapped between groups in a classroom, which stickers with numbers would not.
  (Maintainer's decisions, 2026-12-16:)
  - **No timeout by default.** `choose()` waits as long as it takes and, while no free module of
    its kind is on the bus, prints a reminder about every 5 s. `choose(text, timeout_ms=…)` gives
    up after the delay: the object is then unbound and behaves as a missing module.
  - **The sentence comes from the caller.** The library prints the text as given; the block
    supplies the French sentence. Technical messages (Jxx) stay in English.
  - **On the screen.** The library prints to the console only, since it does not import `steami`.
    The "choose the button" block also generates code that shows the sentence on the board's
    screen (`Screen` from `steami`).
- **Matching stays strict.** A `KeycapButton` never takes a Rotary Button, although the latter
  also has a button service: it requires a button and no rotary encoder.
- A `device_id=` argument binding an object to one given module (what Jacdac roles do) is left out
  unless a real use asks for it.

### Power

The board cannot take part in the Jacdac power negotiation: its bus supply is always on, with no
limiter or switch (see Hardware). In Jacdac terms it is a low-current provider, which the
specification leaves out of the negotiation (the exact current limit of that category is to be
confirmed in the Jacdac electrical specification).

- **No negotiation.** The library recognises the `shutdown` frames of power providers (16 fixed
  bytes, `15 59 04 05 5A C9 A4 1F AA AA AA AA 00 3D 80 00`, service index 0x3D) so as not to
  mistake them for anything else, and never sends one.
- **A hint for the student.** The specification says that hearing `shutdown` frames means a
  high-power provider is on the bus. The library looks for its power service in the announces
  instead, already kept by the bus. If a servo, a relay or an LED strip is used and there is none,
  it prints one coded message (J05) asking to plug in the Power module.
- **What the library commands stays within budget:** LED current cap and default brightness, as
  under Actuators.
- **Power module (kit B).** It negotiates by itself with other power providers. `PowerModule` is a
  plain client: `status()` from `power_status`, and `was_overloaded()` from the
  `power_status_changed` event, so that the blocks and the wiki can warn about an overload. One
  module is two devices on the bus: the object looks at both. **No `on()`/`off()`** (maintainer's
  decision, 2026-12-24): a module that feeds the chain alone also cuts itself when `allowed` is
  written to 0, and only comes back once its charger is unplugged and plugged in again (bench).
- **To measure on the bench before the wiki says anything:** with the Power module plugged in,
  two sources feed the 5 V rail at once. D25 should keep current from flowing back into the
  board's boost converter, and the rail should sit at the higher of the two voltages. Measure
  `5V_JD_PWR` with and without the Power module, on USB and on battery.
- **Board off, bus powered** (maintainer's decision, 2026-12-16). With the Power module, the bus
  stays powered while the STeaMi is off. If a module pulls the data line high, current may flow
  into PB6/PB7 of the unpowered STM32 through its protection diodes: measured in the same bench
  task. If it does, the wiki says not to leave the Power module plugged in while the board is off.

### Missing module

Same convention as the `steami` function classes: reads return `nan` (MicroPython) / `NAN`
(Arduino) or `None`/`false` for non-numeric values, actions do nothing, and a coded message is
printed once per object, in the same format as the `steami` messages but from the `jacdac` package
itself, which does not import `steami` (for example
`[STeaMi] RGB ring: not on the Jacdac bus (J01)`). No exception reaches the student.

`nan` is kept, like the board's own classes (maintainer's decision, 2026-12-16). The board's
screen already shows "--" for `nan` (`steami_screen`); only the console shows "nan". Methods that
take numbers (`fill`, `set_pixel`, `set_brightness`, later `set_angle` and `vibrate`) ignore the
call when one of their values is `nan`, colour tuples included, instead of raising: the ring stays
as it is while the slider is unplugged. A conversion written by the student (`int(nan)`) still
raises; the wiki explains "--" and the "module connected?" block.

### Reading values

- Sensors are read on demand with a register get (a round trip takes about 1 ms on the bench),
  with a short timeout and one or two retries. No streaming by default: it keeps the bus quiet and
  the MicroPython load low.
- Values are given in the units a student expects, with the same conventions as the board's own
  classes: percent (0 to 100) for light level, slider position and magnet strength; clicks for the
  rotary encoder; degrees Celsius and percent for the Env Sensor; centimetres for the ultrasonic
  sensor (Jacdac gives metres); g for the accelerometer.

### Events

- The bus decodes event packets in the background (see below) and sets flags on the module
  objects: `was_pressed()`, `was_released()`, and a press counter, with the same semantics as
  `Buttons` in the `steami` package. Repeated events (same counter) count once.
- Magnet Sensor: `is_detected()`, `was_detected()`. Accelerometer (kit B): the Jacdac gestures
  (shake, tilt, free fall) as `was_gesture(name)` flags; the exact list is left to the builder,
  matched with the board's own `Accelerometer` where names exist.

### Background listening

- MicroPython: the UART ring buffer (4096 bytes) is drained and decoded at every API call, and also
  in the background by a soft callback, so that events are not lost while the student program
  sleeps. Timer every ~20 ms or `UART.irq(UART.IRQ_RXIDLE)`: builder's choice after measuring both
  on the board. The callback is scheduled (never hard IRQ) and does not allocate in the common
  path.
- Arduino: circular DMA reception; frames are decoded in `poll()`, called from every public method
  and from a timer callback, like the deferred interrupt work elsewhere in the library.

### Actuators

- Current cap (designer's call): the first bench task writes `max_power` on the bench ring, reads
  it back and measures the current at full white with a USB meter (or the BQ27441 current on
  battery). If the module ignores the register, the cap is enforced in the library instead: the
  brightness is limited from the pixel count so that the worst case stays under budget.
- RGB Ring: `fill(color)`, `set_pixel(i, color)`, `show()`, `clear()`, `set_brightness(percent)`,
  `num_pixels()`. `fill()` and `clear()` act at once; `set_pixel()` writes to a buffer that
  `show()` sends (maintainer's decision, 2026-12-16), so that a pixel-by-pixel animation sends one
  frame per `show()`. Colours as `(r, g, b)` tuples in MicroPython and as a `SteamiRgb`/`uint32_t` in
  Arduino, matching what the board's `Led` and `Screen` classes already take. On binding, the
  library writes a low default brightness (around 10 %) and a safe current cap (`max_power`).
- **The cap is shared.** The connector gives 100 mA in all, so the LED budget (around 60 mA, to be
  checked on the bench) is split between the LED modules bound at that moment, and written again
  to each of them when one arrives or leaves. Two rings get about 30 mA each.
- Kit B (second phase): `Haptic.vibrate(ms, percent)`, `Relay.on()/off()/is_on()`,
  `Servo.set_angle(deg)` with one object per output, `Servo(output=1)` and `Servo(output=2)`
  (maintainer's decision, 2026-12-24: the module announces two servo services), `RgbStrip` with the same methods as `RgbRing` (the LED strip service
  takes LightVM programs: only the few commands needed for fill and set pixel are encoded),
  `PowerModule.status()` and `was_overloaded()`.

### Where the code lives

- MicroPython: `lib/jacdac/` in micropython-steami-lib, marked `.not-frozen`, as **flat modules**
  (maintainer's decision, 2026-12-16), since the editor and the wiki button only copy flat files:
  - `jacdac.py`: the bus and the `Service` and `Module` bases;
  - one file per module with its services: `jacdac_rgbring.py`, `jacdac_slider.py`…;
  - `jacdac_native.py`: the viper functions only (see Distribution).

  The student always writes `from jacdac import RgbRing`: a module-level `__getattr__` in
  `jacdac.py` imports `jacdac_rgbring` on first use, so a program only loads what it uses. The
  editor picks files from `import` statements and cannot see lazy imports: it needs a dependency
  rule ("`RgbRing` in the code ⇒ also copy `jacdac_rgbring`"). The layout would still hold if the
  package were frozen one day.
- Arduino: `lib/jacdac/` in arduino-steami-lib (`SteamiJacdac.h`, `JacdacBus`, services, modules),
  exported in the Library Manager package like the other drivers.
- This design is kept in micropython-steami-lib; the Arduino implementation plan links to it.

### Distribution (MicroPython)

Maintainer's decisions, 2026-12-16.

- **Precompiled, never frozen.** The package is shipped as `.mpy` files, flat like the sources;
  the `.py` sources stay in the repo for reading and debugging. Nothing is added to the firmware.
  A `.mpy` is 3 to 5 times smaller than its source (the bench prototype `jd.py`: 2,826 → 1,290
  bytes), copies faster and is not compiled on the board.
- **Built with the firmware.** The CI of micropython-steami-lib compiles the `.mpy` files in the
  same release as the firmware, with the `mpy-cross` of the `micropython-steami` submodule at the
  commit the firmware is built from, `-O3 -march=armv7emsp`: viper code follows the firmware. The
  release carries `jacdac-mpy-vX.Y.Z.zip` next to the firmware, and a `SHA256SUMS` covering both.
  No separate repo.
- **Older or newer firmware.** The loader (`py/persistentcode.c`) checks native code against the
  `.mpy` sub-version and the architecture, while bytecode only needs the major version (6). Many
  school boards will not be updated, so viper code lives only in `jacdac_native.mpy` (CRC and frame
  splitting). `jacdac` imports it in a `try`; if it fails, it uses plain-Python versions of the
  same functions and prints `J03` once (update the firmware for better performance). The program
  still works, only slower. The plain-Python versions are also what the CPython mock tests run,
  since CPython cannot run viper; a bench test checks that both give the same results.
- **Size budget, checked in CI.** `jacdac.mpy` plus `jacdac_native.mpy` at most 7.5 KB (first set
  at 4 KB; raised during step 1 and confirmed by the maintainer, see Bench results), each module
  file at most 1.5 KB; the CI fails beyond. A bench task measures the free heap after
  `import jacdac` and one module, against the same program without Jacdac; the figure goes into
  this document, with no blocking threshold at first.
- **Vittascience editor (step 4).** The editor embeds the `.mpy` files in the interfaces repo and
  copies them with `uploadBinaryToFS` to the root of `/flash`, following a dependency rule
  (class used ⇒ files to copy: `jacdac.mpy`, `jacdac_native.mpy`, `jacdac_rgbring.mpy`). It
  deletes any `jacdac*.py` left on the board, since MicroPython imports a `.py` before a `.mpy` of
  the same name. The simulator keeps its JavaScript copy and needs no `.mpy`. The embedded copy is
  updated by hand at first: a pull request in interfaces copies the release zip and checks it
  against `SHA256SUMS`; a `suivre-*` robot comes later, once the format is stable.
- **Wiki button (step 5, to be tried).** The plugin reads the `.mpy` files of the pinned release
  as binary, the component writes them as they are to `/ram` (base64 decoded on the board), and
  `jacdac` becomes the one exception to the rule that drops the button for `.not-frozen` drivers.
  The "Ouvrir dans Vittascience" link sends only the student code; the editor adds the library. If
  the trial fails, Jacdac examples keep only the Vittascience link: the pages are not blocked.
- **Outside the editor.** A `package.json` for `mip` points to the release `.mpy` files
  (`mpremote mip install github:steamicc/micropython-steami-lib/lib/jacdac`); the README explains
  how to copy the files by hand with Thonny.

### Tests

- MicroPython mock tests: a fake UART that replays recorded frames (the bench captures, e.g.
  `sniff2.txt`) and records what is sent: CRC, framing, announce parsing, device matching, event
  dedup, missing-module behaviour, `nan` arguments ignored, rebind after restart. They run the
  plain-Python versions of the native functions.
- CI: the `.mpy` build and its size budget (see Distribution).
- Arduino native tests: the same frame and matching logic, platform-free.
- Bench tasks before the code relies on them: the broadcast `services` command (Discovery),
  whether the ring honours `max_power` and the current it draws (Actuators), and in phase 2 the
  5 V rail with the Power module, board on and off (Power).
- Bench measurements reported in the pull request: CPU share of the background listening with
  6 modules and the reference animation frame rate (Anti-goals), free heap (Distribution), viper
  and plain-Python functions giving the same results.
- V1b: schematic check and a quick try on a bench V1b before the first release (Hardware).
- Hardware tests on the bench V1c: light sensor and RGB ring now; then each kit A module, one at
  a time, when the maintainer puts it on the bench (the kit is available).

### Delivery order

1. MicroPython: bus, `Service` and `Module` bases, Light Sensor and RGB Ring (already tested on the
   bench), mock tests, bench tests. Then each other kit A module, one at a time, added only once it
   has been plugged in and tested on the bench (maintainer's decision, 2026-12-16): no untested
   class reaches the students.
   The release also publishes the `.mpy` files (see Distribution).
2. Arduino: the whole kit A in one go, once it is complete in MicroPython (maintainer's decision,
   2026-12-16): porting a settled protocol costs less, and the blocks and the simulator only use
   MicroPython. The same API, native and bench tests. Release.
3. Samples: one per kit A module in micropython-steami-sample (with `main-vittascience.py`) and
   arduino-steami-sample.
4. Vittascience blocks (interfaces repo), generated from the samples' `main-vittascience.py`, in a
   Jacdac category, with the `.mpy` copy and its dependency rule.
5. Wiki: a "Modules Jacdac" page per language (MicroPython, Arduino, Blocs), the power warning on
   the hardware page, once the versions are pinned; the "Essayer sur la carte" trial with `.mpy`
   files.
6. Kit B, through the same steps.

Scope of the first implementation plan (designer's call): step 1 only, in micropython-steami-lib,
up to the Light Sensor and the RGB Ring; each further kit A module is a small follow-up task. Step 2 gets its own plan in arduino-steami-lib once step 1 is merged, and
steps 3 to 5 their own plans in their repos once the versions are pinned. Kit B is not in scope now.

### Simulator (step 4, interfaces repo)

The STeaMi simulator of the editor (`openInterface/steami/assets/js/simulator/`) does not run the
real drivers: it runs the Python program in the browser with simulated copies that keep the same
API, and shows a module card in its panel when the code matches the card's pattern (for example
`/\b(?:Battery|BQ27441)\s*\(/`), as for the Grove modules.

- **A simulated `jacdac` package, without a bus.** Same API (`RgbRing`, `Slider`,
  `KeycapButton`…), wired to the panel. Simulating frames and running the real library is
  rejected: the browser does not run viper, and decoding 1 Mbaud frames there would show the
  student nothing more.
- **Added from the code.** `RgbRing()` makes an "RGB ring" card appear with its pixels drawn; a
  `Slider()` a slider, a `KeycapButton()` a clickable button. `RgbRing(1)` makes a second card
  appear. The card goes when the block goes.
- **Simulated unplugging.** Each card has a "connected" box. Unticked, the simulated library
  behaves like the real one: `nan`, the coded message once, actions ignored; ticked again, the
  object binds again. `choose()` is answered by acting on a card.
- **Same behaviour as the board:** `jacdac.devices()` lists the connected cards; remembered
  presses and the default brightness follow the real rules.
- **No drift.** The simulated copy is a second copy of the API: the STeaMi checks of the
  interfaces repo (`check-steami.py`, `test-steami-simulator.mjs`) should check its classes and
  methods against `lib/jacdac` and run every Jacdac `main-vittascience.py` in the simulator. What
  these scripts already check for the other classes is to be looked at when planning step 4.
- Power (Power module, the "plug in the Power module" hint) is simulated only with kit B, and only
  if a sample uses it.

### Memory cost (designer's call)

The RAM cost of importing the bus and one module (`.mpy`, against the same program without
Jacdac), and of the background listening, is measured on the board and reported in each pull
request, with a student-size program running alongside (screen and buttons).

## Bench results

2026-12-16, V1c under MicroPython v0.72.2, the six kit A modules in series (traces in
`~/sandbox/steamicc/essais/essais-jacdac-2026-12-15/`: `scan-2026-12-16.txt`, `t10_services.py`,
`t11_max_power.py`, `m1_mesures.py` to `m6_fond.py`).

- **Fast start.** A broadcast frame needs the device id `service class (u32 LE) + AA AA AA AA`
  (the broadcast mark of jacdac-c) and packet service index 0x3D. With it, the control `services`
  command makes the Microsoft Research ring announce within 5 ms, but the five KittenBot modules
  ignore it: their first announce comes at their usual pace, up to 518 ms later (three runs,
  same spread as without the command). The library still sends it, then waits 600 ms
  (`DISCOVERY_MS`) on the first call.
- **Product identifiers.** Keycap Button 926152985, Rotary Button 984959466 (it once took more
  than 80 ms to answer), Slider 1054684252, Light Sensor 1017391393, Magnet Sensor 1018441315,
  Microsoft Research ring 946180442.
- **max_power is honoured.** With the ring back on the bench, full white, the ring's
  `actual_brightness` (register 0x180) reads 34 with `max_power` at 60 mA and 161 at 200 mA. The
  shared cap is enough; no extra brightness limit in the library.
- **Size.** `jacdac.mpy` 5,613 bytes and `jacdac_native.mpy` 839 bytes (6,452 together), Light
  Sensor 372, RGB Ring 1,465, `jacdac_devices.mpy` 722 (the `devices()` table, moved out of the
  base to save room). The 4 KB budget could not hold the bus, the module binding and the messages;
  the maintainer set the CI budget to 7 KB (2026-12-16). Raised to 7.5 KB on
  2026-12-23, for the client announce.
- **Heap.** `import jacdac` plus `LightSensor` takes 9,936 bytes; the first call takes 5,488 more,
  4,096 of which are the UART ring buffer.
- **Background listening.** Timer every 50 ms, a gone-module check every 200 ms, and only the
  bytes waiting are read (`uart.read()` without a size waits for the character timeout, about
  5 ms per call). CPU share with the six modules: 2.5, 5.3 and 4.9 % over three 10 s windows
  (measurement noise about 0.5 %); at 20 ms it was 5.3 to 5.8 %. The UART idle interrupt was not
  tried.
- **Kit A capture** (2026-12-16, firmware v0.73.0, `k1_kit_a.py` and `k1b_keycap.py` with their
  traces). Keycap Button: pressure 0 or 0xFFFF only; `down` (0x01, no payload), `up` (0x02, held
  time u32 ms) and `hold` (0x81, held time) every 500 ms while held; two presses 170 ms apart give
  two down/up pairs. Rotary Button: 20 clicks per turn (register 0x180), with a clicker; position
  counts up clockwise (0 to 22 for one turn); its button sends the same events. Slider: u0.16 with
  8-bit resolution, 0 to 0xFF00 (99.6 %) end to end. Magnet Sensor: variant 1 (analog, both poles);
  with a magnet (`k5_magnet.py`, `k5b_magnet.py`), the strength reads 0 below 12.5 % and moves in
  steps of 1.6 % above, `active` comes at about 19 to 20 % and `inactive` when the reading falls
  back to 0; the face tried gave negative values (up to 37.5 % at contact), the other face gave
  nothing (to be confirmed: one pole only, or a gesture missed). The library takes 20 % as
  "detected" until the first event. Streaming is off by default on all four (interval 100 ms). The
  `identify` blink was not checked module by module.
- **Kit A measurements** (2026-12-16, `m7_kit_a.py`, the branch's `.mpy` files in `/flash/lib`).
  `import jacdac` plus `KeycapButton` takes 10,704 bytes of heap and the first call 5,808 more;
  the six modules bound together take 25,008 bytes in all (UART buffer included). CPU share of the
  background listening with the six modules bound and three of them listening to events: 1.9, 4.8
  and 5.0 % over three 3 s windows, as in step 1. Sizes: Keycap Button 986 bytes, Rotary Button
  495, Slider 434, Magnet Sensor 789, `jacdac_choose.mpy` 1,176; bus and bases 6,735 of the 7,168
  budget (6,661 before the review fixes of the event counters).
- **KittenBot RGB Ring** (2026-12-16, release v0.74.0 installed with `mip`,
  `k7_anneau_kittenbot.py` and its trace), in place of the Microsoft Research ring. `devices()`
  names it "RGB Ring"; 8 pixels, LED variant 2 (ring). Its own defaults are brightness 100 (of 255)
  and `max_power` 75 mA; the library writes 26 and 60 mA, which it keeps. `max_power` is honoured:
  at full white and full brightness, `actual_brightness` reads 44 at 60 mA (the Microsoft Research
  ring read 34). After a control reset it goes back to its defaults, and the library writes its
  settings again at the next call. The bench tests pass with it (9/9).

## Left to the builder

- Background mechanism on MicroPython (Timer or UART idle IRQ), its period, and which functions go
  to `jacdac_native` beyond the CRC and frame splitting.
- How `package.json` follows each release.
- Exact timeouts, retry counts and the collision back-off.
- The current cap and default brightness values, within the limits above, checked on the bench.
- The DMA channel and the timer used on Arduino.
- The message codes and their texts (J01 missing module, J02 several modules and J03 old firmware
  are examples).
- Internal file layout of each package and the README contents.
- Block shapes and labels, within the generator already used for the other blocks.
