# Jacdac modules for students, in MicroPython and Arduino — design

Status: draft, 2026-12-15, updated 2026-12-16. Issue: https://github.com/steamicc/micropython-steami-lib/issues/770.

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
  buttons, radio). The CPU and RAM cost is measured on the board and reported in the pull request.
- The Jacdac code costs RAM to a program that uses a single module. The package is not frozen
  (see below), so it is compiled on the board at import: a program only loads the bus, the
  services and the modules it uses.
- A module draws more current than the connector gives and the board resets or browns out (see the
  power constraint). The default settings must be safe with a kit module plugged straight in.
- A program hangs because a module is missing or unplugged mid-run. Reads give "no value", actions
  do nothing, one coded message is printed, and the program goes on.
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

### Physical layer (measured on the bench)

- 1 Mbaud, 8N1, idle high. Each frame: a break of about 11 µs, 50 to 189 µs of idle, the bytes,
  then a **final break of 12 µs**. Without the final break, the RGB ring (an STM32 module running
  jacdac-stm32x0) ignores every frame: its receiver ends a frame on the framing error that the
  break causes. The Padauk-based light sensor relies on the size field and answered without it.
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
- **Arduino**: the core (STM32duino 3.1.0 pinned in `outils.json`) runs at 32 MHz. Its
  interrupt-driven `Uart` reception loses bytes at 1 Mbaud. The bench sketch used register polling
  with interrupts off; the library needs DMA reception (circular) and register-level sending. The
  DMA channel must not clash with those already used (SAI for the microphone, SPI for the screen).
- Library conventions: one package per directory under `lib/` with `manifest.py`, `README.md` and
  `examples/`; mock tests (MicroPython) and native tests (Arduino) are mandatory; drivers do not
  print, the board layer prints coded messages (`[STeaMi] <who>: <detail> (Exx)`).
- The MicroPython package is **not frozen** in the firmware (maintainer's decision, 2026-12-16): it
  carries a `.not-frozen` marker (`tests/test_frozen_manifest.py`) and is copied to `/flash` with
  the program. It is compiled on the board at import, which costs heap, and it disappears at every
  firmware flash (the DAPLink erases the whole flash).
- Drivers are self-contained (CONTRIBUTING.md: no cross-driver dependency): the `jacdac` package
  does not import `steami`.
- The Vittascience editor already has a way to copy Python libraries to the board when a program
  imports them (`LIBRARIES_PATH` in the common code of the interfaces repo, used by other boards,
  empty for STeaMi so far). It fetches single `.py` files, not directories: the MicroPython file
  layout has to fit it.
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
  left = KeycapButton.choose("left")    # prints "press the left button"
  right = KeycapButton.choose("right")  # prints "press the right button"
  ```

  `choose()` prints the instruction, waits for an action on a module of that kind that nobody holds
  yet (a press for the Keycap Button and the Rotary Button, a turn for the Rotary Button, a move
  for the Slider), then binds to it durably. It always waits, even when only one free module is
  present, so that a program behaves the same in every case. In blocks: "left button ← the button
  I press". Sensors cannot be designated this way: they keep object numbers and `identify()`.
  The link between an action and a physical button comes from a gesture, so it survives modules
  being swapped between groups in a classroom, which stickers with numbers would not.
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
  high-power provider is on the bus. If a servo, a relay or an LED strip is used and no `shutdown`
  frame has been heard for a few seconds, the library prints one coded message asking to plug in
  the Power module.
- **What the library commands stays within budget:** LED current cap and default brightness, as
  under Actuators.
- **Power module (kit B).** It negotiates by itself with other power providers. `PowerModule` is a
  plain client: `on()`/`off()` through the `allowed` register, `status()` from `power_status`,
  and an overload flag from the `power_status_changed` event, so that the blocks and the wiki can
  warn about an overload.
- **To measure on the bench before the wiki says anything:** with the Power module plugged in,
  two sources feed the 5 V rail at once. D25 should keep current from flowing back into the
  board's boost converter, and the rail should sit at the higher of the two voltages. Measure
  `5V_JD_PWR` with and without the Power module, on USB and on battery.

### Missing module

Same convention as the `steami` function classes: reads return `nan` (MicroPython) / `NAN`
(Arduino) or `None`/`false` for non-numeric values, actions do nothing, and a coded message is
printed once per object, in the same format as the `steami` messages but from the `jacdac` package
itself, which does not import `steami` (for example
`[STeaMi] RGB ring: not on the Jacdac bus (J01)`). No exception reaches the student.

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
  `num_pixels()`. Colours as `(r, g, b)` tuples in MicroPython and as a `SteamiRgb`/`uint32_t` in
  Arduino, matching what the board's `Led` and `Screen` classes already take. On binding, the
  library writes a low default brightness (around 10 %) and a safe current cap (`max_power`).
- **The cap is shared.** The connector gives 100 mA in all, so the LED budget (around 60 mA, to be
  checked on the bench) is split between the LED modules bound at that moment, and written again
  to each of them when one arrives or leaves. Two rings get about 30 mA each.
- Kit B (second phase): `Haptic.vibrate(ms, percent)`, `Relay.on()/off()/is_on()`,
  `Servo.set_angle(deg)`, `RgbStrip` with the same methods as `RgbRing` (the LED strip service
  takes LightVM programs: only the few commands needed for fill and set pixel are encoded),
  `PowerModule.on()/off()`.

### Where the code lives

- MicroPython: `lib/jacdac/` in micropython-steami-lib, marked `.not-frozen`. The bus, the
  services and each module are in separate files, so that a program loads only what it uses, and
  the layout fits the editor's copy of single `.py` files (the exact split, a package with lazy
  `__getattr__` like `steami` or flat modules, is left to the builder after checking what
  `LIBRARIES_PATH` accepts). The wiki explains how to copy the library to `/flash` outside the
  editor (`mpremote`, Thonny).
- Arduino: `lib/jacdac/` in arduino-steami-lib (`SteamiJacdac.h`, `JacdacBus`, services, modules),
  exported in the Library Manager package like the other drivers.
- This design is kept in micropython-steami-lib; the Arduino implementation plan links to it.

### Tests

- MicroPython mock tests: a fake UART that replays recorded frames (the bench captures, e.g.
  `sniff2.txt`) and records what is sent: CRC, framing, announce parsing, device matching, event
  dedup, missing-module behaviour, rebind after restart.
- Arduino native tests: the same frame and matching logic, platform-free.
- Bench tasks before the code relies on them: the broadcast `services` command (Discovery),
  whether the ring honours `max_power` and the current it draws (Actuators), and in phase 2 the
  5 V rail with the Power module (Power).
- Hardware tests on the bench V1c: light sensor and RGB ring now; then each kit A module, one at
  a time, when the maintainer puts it on the bench (the kit is available).

### Delivery order

1. MicroPython: bus, `Service` and `Module` bases, Light Sensor and RGB Ring (already tested on the
   bench), mock tests, bench tests. Then each other kit A module, one at a time, added only once it
   has been plugged in and tested on the bench (maintainer's decision, 2026-12-16): no untested
   class reaches the students.
2. Arduino: the same API, native and bench tests. Release.
3. Samples: one per kit A module in micropython-steami-sample (with `main-vittascience.py`) and
   arduino-steami-sample.
4. Vittascience blocks (interfaces repo), generated from the samples' `main-vittascience.py`, in a
   Jacdac category.
5. Wiki: a "Modules Jacdac" page per language (MicroPython, Arduino, Blocs), the power warning on
   the hardware page, once the versions are pinned.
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

The RAM cost of importing the bus and one module, and of the background listening, is measured on
the board and reported in each pull request, with a student-size program running alongside (screen
and buttons).

## Left to the builder

- Background mechanism on MicroPython (Timer or UART idle IRQ), its period, and the viper parts.
- Exact timeouts, retry counts and the collision back-off.
- The current cap and default brightness values, within the limits above, checked on the bench.
- The DMA channel and the timer used on Arduino.
- The message codes and their texts (J01 missing module and J02 several modules are examples).
- Internal file layout of each package and the README contents.
- Block shapes and labels, within the generator already used for the other blocks.
