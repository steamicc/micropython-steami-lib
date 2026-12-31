# jacdac

MicroPython client for the Jacdac modules of the KittenBot kits, and for those of the
Climate Action Kit of Forward Education, plugged on the Jacdac connector of the STeaMi (J5/J6).
One class per module, named after it; the library finds the module on the bus by itself.

```python
from jacdac import LightSensor, RgbRing

sensor = LightSensor()
ring = RgbRing()
ring.fill((0, 0, sensor.light_level() * 255 / 100))
```

Design: [docs/superpowers/specs/2026-12-15-jacdac-design.md](https://github.com/steamicc/micropython-steami-lib/blob/main/docs/superpowers/specs/2026-12-15-jacdac-design.md).

## Install

The base of the library (the bus, `devices()`, `choose()`) is **in the firmware**. The driver of
each module is not: copy the drivers to `/flash` next to the program, or to `/flash/lib`. Each
release of micropython-steami-lib attaches them precompiled (`jacdac_*.mpy` and
`jacdac-mpy-vX.Y.Z.zip`). They need the firmware of the same release: an older one has no base.

- mpremote: `mpremote mip install github:steamicc/micropython-steami-lib/lib/jacdac`
- Thonny: download the `.mpy` files of the release and copy them to the root of the board.
- Vittascience: the editor copies the drivers when a program uses them.

`from jacdac import Slider` looks for `jacdac_slider`, and without this file it raises
`AttributeError: Slider`, as for a name that does not exist.

A firmware flash erases `/flash`: copy the drivers again afterwards. A copy of the base left in
`/flash/lib` is ignored, but one at the root of `/flash` takes the place of the one of the
firmware: remove it. The `.py` sources of this folder also run as they are
(`mpremote soft-reset mount lib/jacdac run main.py`), compiled on the board.

## The modules seen by a computer

A web page connected by USB can read the frames of the Jacdac line while the program runs, with
nothing to add to the program: the port gives them to `_jacdac_bridge`, a C module of the
firmware. Contract of the memory that the page reads:
[2026-12-28-jacdac-usb-bridge-design.md](https://github.com/steamicc/micropython-steami-lib/blob/main/docs/superpowers/specs/2026-12-28-jacdac-usb-bridge-design.md).

## Modules

| Class | Module | Methods |
| --- | --- | --- |
| `KeycapButton(number=0)` | Keycap Button | `is_pressed()`, `was_pressed()`, `was_released()`, `get_presses()` |
| `LightSensor(number=0)` | Light Sensor | `light_level()`: percent, 0 to 100 |
| `MagnetSensor(number=0)` | Magnet Sensor | `strength()`: percent, 0 to 100 (0 below about 12 %); `is_detected()`, `was_detected()` |
| `RotaryButton(number=0)` | Rotary Button | `position()`: clicks, 20 per turn, counting up clockwise; and the Keycap Button methods |
| `Slider(number=0)` | Slider | `position()`: percent, 0 to 100 |
| `RgbRing(number=0)` | RGB Ring | `fill(color)`, `clear()`, `set_pixel(i, color)`, `show()`, `set_brightness(percent)`, `num_pixels()` |
| `EnvSensor(number=0)` | Env Sensor (kit B) | `temperature()`: °C; `humidity()`: percent |
| `UltrasonicSensor(number=0)` | Ultrasonic Sensor (kit B) | `distance()`: centimetres |
| `Accelerometer(number=0)` | Accelerometer (kit B) | `read()`: `(x, y, z)` in g; `x()`, `y()`, `z()`, `strength()`; `was_gesture(name)` |
| `Relay(number=0)` | Relay (kit B) | `on()`, `off()`, `is_on()` |
| `Haptic(number=0)` | Haptic Output (kit B) | `vibrate(ms, percent=100)`: at most 10 s; `vibrate(0)` stops |
| `Servo(number=0, output=1)` | Servo (kit B), Breakout Board (Climate Action Kit) | `set_angle(degrees)`; `output` is 1 or 2, or 3 on the Breakout Board |
| `RgbStrip(number=0, length=None)` | RGB Strip (kit B) | the `RgbRing` methods |
| `PowerModule()` | Power (kit B) | `status()`, `was_overloaded()` |
| `MoistureSensor(number=0)` | Moisture Sensor (Climate Action Kit) | `moisture()`: percent, 0 (dry) to 100 (wet) |
| `SolarSensor(number=0)` | Solar Sensor (Climate Action Kit) | `light_level()`: percent, 0 to 100 |
| `SonarSensor(number=0)` | Sonar Sensor (Climate Action Kit) | `distance()`: centimetres |
| `LineSensor(number=0)` | Line Sensor (Climate Action Kit) | `read()`: the light sent back to its three spots, in percent; `is_bright(spot)` |
| `PhSensor(number=0)` | pH Sensor (Forward Education) | `ph()`: 7 is neutral, less is acidic, more is basic |
| `RotaryButton`, `KeycapButton`, `RgbRing` | Dial Button, Touch Sensor, LED Lights (Climate Action Kit) | as for the kit A |

Every module class also has `is_connected()`, `identify()` (the module blinks its status LED, if
it has one), `device_id()` and `release()` (the object gives its module back, see below).
`jacdac.devices()` prints the modules on the bus.

- Button presses are heard in the background from the first call of one of the object's methods
  on, as with the board's own `Buttons`: `was_pressed()` and `was_released()` are true once per
  press or release since the last call, and `get_presses()` gives the presses since its last call
  (at most 255). A press made while the program sleeps counts; call `is_connected()` first in a
  program that sleeps before it reads the button.
- A module sends each event several times, the last copy up to 120 ms after it, and counts its
  events from 1 again when it restarts. The library drops the copies by this count. An event sent
  more than 200 ms after the last one heard is no copy: it is taken whatever its count, so a press
  made between the restart of a module and its announce is not lost. To know when an event was
  sent, the library uses its last look at the bus, every 50 ms in the background: a program that
  holds the board meanwhile makes it fall back on the count alone.
- Right after a restart or a `release()`, an event with the same count and the same kind as the
  last one heard, read less than 400 ms after it, is dropped as a copy. A program that holds the
  board for more than 280 ms in one call just after such an event may get its last copy as a new
  event.
- As long as the program runs, the status LED of the modules blinks briefly twice a second: they
  hear the board. A slow glow means that a module does not hear it.
- The Ultrasonic Sensor of the kit B does not stay on the bus of the STeaMi yet: it goes silent
  after a moment, and `distance()` gives `nan`. See
  [issue 866](https://github.com/steamicc/micropython-steami-lib/issues/866).
- Colours are `(r, g, b)` tuples, 0 to 255; values out of range are clamped.
- `fill()` and `clear()` light the ring at once; `set_pixel()` changes a buffer that `show()`
  sends.
- The ring starts at about 10 % brightness, and its LED current is capped (60 mA shared between
  the rings): the connector gives 100 mA in all.
- Several modules of the same kind: `RgbRing(0)` and `RgbRing(1)` are two rings, taken in the
  order of their device identifiers. An object keeps its module as long as it answers. A number
  past the modules on the bus gives a missing module (J01) until enough modules are plugged.
- A module that is unplugged stays kept for its object: plugged back, it is its again, and no
  other object takes it meanwhile. With a free module of the kind on the bus, the object takes
  that one instead and the unplugged one is free again. An object that goes to another module
  forgets what the first one told it and it did not read yet (a press, a magnet, a gesture); a
  module plugged back keeps them.
- Two objects with the same number use the same module, and each one hears its events:
  `KeycapButton()` made in a function and the one of the main program both count a press.
  MicroPython does not tell the library that an object is dropped, so the library drops the
  listeners that made no call while two other objects of the module were made. An object the
  program keeps stays listened to as long as one of its methods is called in between:

  ```python
  button = KeycapButton()


  def held():
      return KeycapButton().is_pressed()  # a new object at each call


  while True:
      if held():
          ...
      if button.was_pressed():  # one call per turn: no press is lost
          ...
  ```

  If `held()` ran twice or more with no call on `button` in between, `button` could be taken
  for a dropped object: the presses made from then until its next call are lost for it, and it
  listens again from that call on. An object taken away is set up again at that call, as at its
  first one: a sensor gets its settings again, and `MagnetSensor.is_detected()` reads the
  strength until the next event. Eight objects at most listen to one module: a ninth one takes
  the place of another, even one in use, which listens again at its next call.
- The Magnet Sensor tells when a magnet comes and goes: `was_detected()` is true once per
  arrival since the last call, even if the program slept. A magnet already there when the program
  starts is not an arrival: `is_detected()` tells it, `was_detected()` waits for the module to
  tell an arrival, normally when the magnet goes and comes back.
- The three sensors of the kit B sleep after a power-up. The library wakes them at the first call,
  which then takes about 0.2 s, and again if the module restarts. It does the same with the
  sensors of the Climate Action Kit, in case they sleep too. A sensor that still tells after 0.5 s
  that it is not ready gives `nan`, though `is_connected()` is true; it is asked again at the next
  call.
- Asleep, some sensors answer 0. A sensor that tells its status is therefore asked it before a 0 is
  given: a sensor that has just restarted is woken, and the call gives its first true measure, or
  `nan` if it still sleeps.
- The seven modules of the Climate Action Kit were tried on a V1c board. See
  [issue 883](https://github.com/steamicc/micropython-steami-lib/issues/883) for the measures.
- `moisture()` follows the height of the probe that is wet, and not in a linear way. In water it
  gave 0 % at a quarter of the probe, about 59 % at half and 70 % up to the mark. It is not a water
  content: push the probe in up to the mark, and compare with values read in the same soil.
- `SonarSensor.distance()` gives centimetres, as `UltrasonicSensor` does, where the MakeCode
  extension of the kit gives metres. It jumps from one reading to the next: from 42 to 54 cm for a
  box at 50 cm. Read it several times and keep the middle value. Without an echo, and just after
  the module is plugged in, it can give several metres.
- `PhSensor` is written from the Jacdac specification and catalog too, and was not tried on the
  real module yet. The library does not calibrate the probe: check `ph()` in a buffer solution of
  known pH before trusting it.
- The library knows a module by its services. The Solar Sensor and the KittenBot Light Sensor have
  the same one, so `SolarSensor` and `LightSensor` accept both modules; likewise for `SonarSensor`
  and `UltrasonicSensor`, and for the Dial Button, the Touch Sensor and the LED Lights with the
  Rotary Button, the Keycap Button and the RGB Ring. With both modules on the bus, each object
  takes the first free one: check which with `device_id()` and `jacdac.devices()`.
- `LineSensor` numbers its spots 1, 2 and 3 from left to right, seen from above with the spots at
  the front. The board of the module names them differently: `IR2`, `IR1` and `IR3`. The module
  only answers 0 or 100 %: 100 over a bright surface, 0 over a black line **or with nothing in
  front**. A lifted sensor therefore sees black everywhere. Without the module, `read()` gives
  three `nan` and `is_bright()` is false.
- By their services, three modules of the Climate Action Kit use a class of the kit A:
  `RotaryButton` for the Dial Button, `KeycapButton` for the Touch Sensor, `RgbRing` for the LED
  Lights. One full turn of the Dial clockwise adds 20 to `position()`.
- The Breakout Board of the Climate Action Kit has its own battery. Join it to the STeaMi with a
  Jacdac cable **without the 5 V wire** only, each board on its own supply, and never insert the
  STeaMi into its edge connector: the 3.3 V supplies of the two boards would be joined, and the
  Jacdac pin of that connector is not the one of the STeaMi. Joined with that cable, it shows three
  servo outputs and a relay for the pump: `Servo(output=1)` to `Servo(output=3)` and `Relay()`
  drive them (port M, which is output 2, and a real pump were not tried yet). Its servos turn
  from 0 to 270 degrees. It needs no Power module.
- Do not plug the servos of the Climate Action Kit into the Jacdac chain either. Their plug fits,
  but they are plain servos made for the motor ports of the Breakout Board. On the chain, one of
  them moved wildly although no program drove it, and the library cannot see it.
- `Accelerometer` is the Jacdac module; the accelerometer of the board is `steami.Accelerometer`.
  `was_gesture(name)` is true once if the gesture was made since the last call, even if the program
  slept. The names are in `Accelerometer.GESTURES`: `"shake"`, `"freefall"`, `"tilt_up"`,
  `"tilt_down"`, `"tilt_left"`, `"tilt_right"`, `"face_up"`, `"face_down"`, and `"2g"`, `"3g"`,
  `"6g"`, `"8g"` for a force above that value. Another name raises `ValueError`.
- `Accelerometer.read()` wakes a module that restarted, which takes about 0.2 s, and gives `nan` for
  each axis while it still sleeps. Three zeros are a true reading: a free fall.
- The axes of the `Accelerometer` are those of the micro:bit, for a module held with its text
  readable: flat with the components up gives z = -1 g and `"face_up"`, the left edge down gives
  x = -1 g and `"tilt_left"`, the bottom edge down gives y = 1 g and `"tilt_up"`. The KittenBot
  module itself uses other axes and names, which the library corrects.
- A module that restarts forgets what the board wrote to it: a ring or a strip goes dark, a servo
  lets its arm go, a sensor of the kit B sleeps. The library writes it again by itself, in the
  background, as soon as the module announces that it restarted or is plugged back: a ring filled
  once lights up again though the program sleeps or never calls it again.
  - `RgbRing` and `RgbStrip`: the brightness and the LED current cap, then the image last shown
    by `fill()`, `clear()` or `show()`, not the pixels changed by `set_pixel()` since. A strip
    gets its length first, only if a call of the program had to write it (the module held
    another one). The brightness is the last one asked, also by a `set_brightness()` called
    while the module was unplugged. The cap is the current part of the module: with a second
    ring on the bus since the image was shown, half of the budget.
  - `Servo`: the last angle, then the power of the output, for each output, and only when the
    module had acknowledged both before it restarted.
  - The sensors of the kit B (and those of the Climate Action Kit): woken, so that a gesture made
    before the next call of the program is heard.
  - Only to the module that got them, also when it was unplugged and plugged back. A module
    plugged in its place gets nothing before the next call of its object: then a ring or a strip
    with the same number of LEDs shows the image, and the arm of a servo does not move before the
    next `set_angle()`. Once the object went to another module, the first one gets nothing more.
  - A ring plugged back after the program called another ring meanwhile waits for the next call
    of its object: its part of the LED current changed while it was away. A ring that restarted
    and stayed on the bus still gets its new cap at once when another ring joins, even if its
    object made no call since: the rings together never take more than the budget.
  - One frame every 50 ms, the first one 50 to 150 ms after the library read that the module
    restarted, in the order they were first written: the cap before the pixels, the angle
    before the power. A ring has its image back 100 ms after that first frame (not measured on
    real modules). The pixels never leave without the cap before them, nor the power without
    the angle. These frames ask for no acknowledgement: one that is lost is not sent again
    before the next call of the object. So a servo whose replayed angle frame is lost while
    the power frame arrives is switched on at the angle its module starts with: the risk that
    remains.
  - A write of the program that a ring, a strip or a sensor does not acknowledge (three tries)
    is written again the same way, about 50 ms later, restart or not: the brightness, the cap
    and the image, all of them and in that order, once. A ring that was deaf when `fill()` was
    called, restarting for instance, thus shows the image though the program never calls again.
    This does not wait for the end of the 2 s below, and neither starts nor shortens them:
    when the module then announces that it restarted, its frames leave 50 ms later, or 2 s
    after the last frame written for an earlier restart. A restart already read that waits
    for these 2 s keeps its time.
  - Never for a `Servo`: an angle or a power that the module did not acknowledge is forgotten,
    with the older angle of that output, whichever object asked it, and the output stays off
    until the next call, which tries again. The library never
    switches a servo on by itself on an angle that its module did not acknowledge.
  - Between two exchanges of the program: never inside a frame, nor while an answer is awaited.
    A method that makes several exchanges (the first call after a restart, the wake-up of a
    sensor) may see one of these frames, for another module, leave between two of them.
  - Before each frame the library checks that the module is on the bus, with the same service
    at the same place. If not, it forgets what it kept for it: the next call of the object
    writes.
  - At most once every 2 s for a module that restarts. One that restarts again within that
    time, even in the middle of these frames, gets them all, from the first one, once the 2 s
    are over: a ring whose plug bounces does not stay dark.
  - Three times in a row at most, the writes not acknowledged that are written again counted
    with the restarts. After three, the library waits for a call of the program after which
    the module has acknowledged the whole of what is kept for it: the settings and the image
    of a ring or a strip, the angle and the power of a servo, the wake-up of a sensor. It
    counts again from there. Calls that get no acknowledgement do not start the count again,
    nor do settings acknowledged without the image: a ring that never acknowledges its image
    is written again three times in a row, however often the program calls.
    A strip that restarts because its image takes too much current is thus tried three times,
    2 s apart, also once the program is over, then left dark: plug the Power module. A ring
    deaf for long that the program called three times meanwhile is not written when it
    announces itself: its next call writes.
  - Known limit: a restart is seen at the announce of the module, twice a second. Two restarts
    between two announces are seen as one, a restart whose first announce is lost may not be
    seen, and a module that restarts in the middle of the frames without the library seeing it
    gets the end of them only (pixels without their cap). The next call of its object writes all.
  - `release()` forgets all that was kept for the module of the object, settings too: nothing
    more is written to it by itself, and a sensor is not woken. An object dropped without
    `release()` (the local variable of a function that returned) still has its module written
    again: the library keeps what was written, by module, and not the objects.
  - A new image or angle asked while the module is unplugged is lost, and the old one is
    forgotten: nothing is shown or moved when the module comes back, until the next `fill()`,
    `show()` or `set_angle()`. A ring still gets its brightness and its cap. For a servo this
    holds whichever object asks the new angle, when it can tell which output it means: it took
    that output before, or another object with the same number and the same output asked the
    angle kept. A `Servo` object with a number that never took a module cannot tell: the
    angle kept is left, and the arm goes back to it when the module comes back.
  - Two objects on the same module (the same output, for a servo): one state is kept for it.
    The module gets the image or the angle asked last, once. The object that did not ask last
    forgets its own image or angle: its next call after a restart writes the settings, never
    its old image over the one of the other object. If it only changes the brightness, the
    ring keeps the image of the other object, also after a restart. The brightness is the one
    asked last for that ring, by either object: after a restart the next call of the other
    object writes that one, not its own older one.
  - It goes on once the program is over, as long as the board is not reset (Ctrl-D, or the RESET
    button): a ring unplugged then lights up again when plugged back, a servo goes back to its
    angle. `clear()` or `release()` at the end of the program avoid it.

  The next call of one of the object's methods after a restart (any of them, `is_connected()`
  too) still writes everything again, acknowledged this time, as the library cannot tell whether
  the frames of the background arrived: the module gets the same image or angle twice, which
  shows nothing. What that call writes and the module acknowledges is not sent again in the
  background. At that call:
  - `fill()`, `clear()`, `show()` and `set_angle()` send the new image or angle alone, without
    the old one first, and the background never sends the old one after it. Any other method
    called first, `set_pixel()` too, writes the old one: a program that calls `set_pixel()` then
    `show()` sends the old image, then the new one.
  - The pixels wait for the cap to be acknowledged, and the power of a servo for its angle. What
    the module does not acknowledge is written again at the next call, and once by the
    background before it, but for a servo (see above).
  - Of two objects on the same module, only the one that asked its image or angle last writes
    it again. A ring plugged in the place of the first one is the exception: each object
    writes its own image there, at its own next call.
  - A method of an object without a module (released, or its module gone from the bus) writes
    nothing and does not wait: `set_brightness()` only keeps the value for the return of the
    ring.

  On a board whose port has no background task, only the next call writes.
- `Relay.is_on()` reads the module. A relay that restarts opens its contact, and the library never
  closes it again by itself, in the background or at the next call: that would switch on a pump
  or a lamp that nobody asked for at that time, maybe once the program is over. The program
  closes it again if it needs to. KittenBot gives 5 V and 1 A at most for the contact: never the
  mains.
- `Haptic.vibrate()` does not wait for the end of the vibration. A vibration cut by a restart of
  the module is never played again.
- The Servo module drives two servos: `Servo(output=1)` and `Servo(output=2)`, one object each.
- `RgbStrip` waits for the module to acknowledge each image, as `RgbRing` does, and sends a lost one
  again.
- `RgbStrip(length=10)` tells the module how many LEDs the strip has; without `length`, the module
  keeps its own setting. The module drives 32 LEDs at most: a longer length becomes 32, without a
  message, and `num_pixels()` tells it. The LED current cap is shared with the rings.
- `PowerModule.status()` is `"POWERING"`, `"OVERLOAD"`, `"OVERPROVISION"` (another source already
  feeds the bus), `"DISALLOWED"`, or `""` without a module. `was_overloaded()` is true once if an
  overload happened since the last call. There is no way to switch the module off: when it feeds
  the chain alone it would cut itself too, until its charger is unplugged and plugged in again.
- Two buttons or two sliders: `choose(text)` binds an object to the module the student touches.
  It prints the text, then waits for a press (a press or a turn on the Rotary Button, a move on the
  Slider) on a module no other object holds, even when only one is plugged in:

  ```python
  left = KeycapButton.choose("Press the left button")
  right = KeycapButton.choose("Press the right button")
  ```

  It waits as long as it takes and reminds every 5 s while no free module of the kind is on the
  bus (J04); `choose(text, timeout_ms=10000)` gives up after the delay, and the object then
  behaves as a missing module.
  A module chosen by `choose()` stays held by its object, even when the program drops that
  object. `release()` gives it back: the module is free at once for another object or another
  `choose()`. A game that one button starts again for each player:

  ```python
  button = KeycapButton.choose("Press your button")
  while True:
      play(button)
      button.release()
      button = KeycapButton.choose("Next player")
  ```
- Every object has `release()`. It stops listening to its module and forgets what the module
  told it (presses, magnet, gestures, overload). Afterwards an object made with a number takes
  its module again at its next call, as a new object would, with the message J02 again each
  time when other modules of the kind are on the bus; an object made by `choose()` stays
  without module (J01). `release()` on an object that never took a module does nothing. When two
  objects share a module (same number) and one releases it, the other one takes it again at its
  next call, unless another object or `choose()` took it meanwhile. A ring that is released
  keeps its part of the LED current as long as it is plugged in.

## Missing module

A program never stops because a module is missing or unplugged: reads give `nan` (the board's
screen shows `--`), actions do nothing, and one line is printed per object:

| Code | Meaning |
| --- | --- |
| J01 | The module is not on the Jacdac bus. For a Power module, a servo, a relay or an LED strip, the message also says when no module at all is heard: the Power module may have lost its charger, which switches off the whole chain. |
| J02 | Several modules of that kind are on the bus; the message says which one is used. |
| J03 | The `.mpy` files were built for another firmware: the library runs slower. Update the firmware. |
| J04 | `choose()` waits for a module of its kind that no other object holds. |
| J05 | The module needs kit B's Power module, and none is on the bus. Never printed for the Breakout Board, which has its own supply. |
| J06 | The Servo module does not have the output asked for. |

Methods that take numbers ignore a call with a `nan` value, so
`ring.fill((0, 0, sensor.light_level()))` does nothing while the sensor is unplugged.

## Power

The connector supply is always on and has no current limiter. Servos, relays, LED strips and
several rings need kit B's Power module.

When every module goes off at once, look at the chain before the program:

- A Power module in the chain **without its charger** switches off the other modules too. Plug
  its charger in, or take it out of the chain.
- The bare pads of two modules that touch can short the supply, and the Power module then cuts
  the chain. Keep the modules apart, on a surface that does not conduct. After a cut, separate
  the modules, then switch the Power module on again.

## Service classes

The module classes are built from one class per Jacdac service (`LightLevelService`,
`LedService`, `ButtonService`, `RotaryEncoderService`, `PotentiometerService`,
`MagneticFieldLevelService`, `TemperatureService`, `HumidityService`, `DistanceService`,
`SoilMoistureService`, `ReflectedLightService`, `AcidityService`, `AccelerometerService`, `RelayService`, `VibrationMotorService`,
`ServoService`, `LedStripService`, `PowerService`), bound to a device and a service index, with `get(reg)`,
`set(reg, payload)` and `command(cmd, payload)`. They are internal, but reach a module the library
does not know yet.
