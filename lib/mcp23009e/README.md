# MCP23009E MicroPython Driver

This library provides a complete driver to control the MCP23009E I/O expander on the STeaMi board.

## Features

- **Full GPIO control**: Configure pins as input/output, read/write levels
- **Pull-up resistors**: Built-in pull-up support
- **Interrupt support**: Hardware interrupts with callback system
- **Pin-compatible API**: `MCP23009Pin` class compatible with `machine.Pin`
- **Register access**: Low-level register access for advanced usage

## Hardware

The base I²C address is \`0x20\` (A0=A1=A2=LOW). On the STeaMi board, the address is \`0x20\`.

STeaMi releases: V1a, V1b and V1c.

## Quick start

### Basic Usage with MCP23009E class

```python
from machine import I2C, Pin
from mcp23009e import MCP23009E
from mcp23009e.const import MCP23009_DIR_INPUT, MCP23009_I2C_ADDR, MCP23009_PULLUP

# Initialize I2C and reset pin
bus = I2C("I2CINT")
reset = Pin("RST_EXPANDER", Pin.OUT)

# Create driver instance
mcp = MCP23009E(bus, address=MCP23009_I2C_ADDR, reset_pin=reset)

# Configure a GPIO as input with pull-up
mcp.setup(7, MCP23009_DIR_INPUT, pullup=MCP23009_PULLUP)

# Read the level
level = mcp.get_level(7)
print(f"GPIO 7 level: {level}")

# Configure a GPIO as output
mcp.setup(0, MCP23009_DIR_OUTPUT)
mcp.set_level(0, MCP23009_LOGIC_HIGH)
```

### Pin-Compatible API with MCP23009Pin

The `MCP23009Pin` class provides a **machine.Pin-compatible** interface:

```python
from machine import I2C, Pin
from mcp23009e import MCP23009E, MCP23009Pin
from mcp23009e.const import MCP23009_I2C_ADDR

# Initialize
bus = I2C("I2CINT")
reset = Pin("RST_EXPANDER", Pin.OUT)
mcp = MCP23009E(bus, address=MCP23009_I2C_ADDR, reset_pin=reset)

# Create a Pin object for a button
btn = MCP23009Pin(mcp, 7, MCP23009Pin.IN, MCP23009Pin.PULL_UP)
print(f"Button state: {btn.value()}")

# Create a Pin object for a LED
led = MCP23009Pin(mcp, 0, MCP23009Pin.OUT)
led.on()   # Turn on
led.off()  # Turn off
led.toggle()  # Toggle state
```

### Interrupts

```python
from machine import I2C, Pin
from mcp23009e import MCP23009E, MCP23009Pin
from mcp23009e.const import MCP23009_I2C_ADDR

# Initialize with interrupt pin
bus = I2C("I2CINT")
reset = Pin("RST_EXPANDER", Pin.OUT)
interrupt = Pin("INT_EXPANDER", Pin.IN)
mcp = MCP23009E(bus, address=MCP23009_I2C_ADDR, reset_pin=reset, interrupt_pin=interrupt)

# Create pin and configure interrupt
btn = MCP23009Pin(mcp, 7, MCP23009Pin.IN, MCP23009Pin.PULL_UP)

def callback(pin):
    if pin.irq_level() == 0:
        print("UP pressed")
    else:
        print("UP released")

btn.irq(handler=callback, trigger=MCP23009Pin.IRQ_FALLING | MCP23009Pin.IRQ_RISING)
```

The handler receives the pin, like with `machine.Pin`. It runs as a soft
IRQ, so it can run some time after the interrupt, for example after a
long `show()` call. By then the button may already be released:

* `pin.irq_level()` gives the level of the event being handled: the level
  captured at the interrupt (INTCAP register), or the level read in GPIO
  for a change the chip did not signal (see below). Use it to tell a press
  from a release.
* `pin.value()` reads the current level again over I2C.

The MCP23009 latches one INTCAP snapshot per interrupt. While an interrupt
is pending, a change on any pin raises no new interrupt, and the read that
clears the interrupt makes the new level the compare reference, so the chip
never signals that change. The driver therefore keeps the last known level
of every interrupt-enabled pin. When it handles an interrupt, it reads
INTF, INTCAP and GPIO, then, for each enabled pin:

1. if the pin is in INTF and its captured level differs from the last
   known level, it reports the captured level;
2. if the current level (GPIO) still differs from the last known level, it
   reports the current level.

So a short tap, released before the driver reads the interrupt, gives a
press then a release, and a button pressed or released while another
button's interrupt was pending is reported too. A captured level equal to
the last known level (a change already reported) is not reported twice.
With a falling-only or rising-only trigger, each reported level is filtered
the same way. Registering a handler takes the current level of the pin as
its last known level, without an event.

Remaining limit: a press and its release that both happen while an
interrupt is pending (between the capture and the read) cancel out and
are not seen.

Events are delivered one handler at a time, in the order the driver read
them. If the driver reads the chip again while a handler runs (a soft IRQ,
or a handler that registers another pin), the new events are queued and
delivered after the ones still waiting, so each pin's press and release
always come in order. The queue holds 8 reads; changes that find no room
are read again from GPIO once the queue is empty (the edges in between are
lost, the last reported level stays right). If a handler raises an
exception, the other queued events are still delivered, then the first
exception is raised again to the caller (the soft IRQ, or the `irq()` call).

Registering a handler (`irq()`, or `interrupt_on_change()`,
`interrupt_on_falling()` and `interrupt_on_rising()`) stores the callback,
then clears a pending interrupt before it enables the pin. A change that
happened before the registration does not call the new handler, even if
its event is still queued. If another pin has a pending event at that
moment, its handler is called during the registration, so the event is not
lost. Calling `irq()` again replaces the previous handler and trigger.

A library that shares the expander with the program follows its pins with
`watch_changes(mask, callback)` (`Buttons` follows the D-pad with it):
`callback(gpx, level)` gets the events of the pins of `mask`, as
`interrupt_on_change()` does, after the program's handlers. A registration
of the program on one of these pins does not replace it and leaves it the
pending event, and `disable_interrupt()` leaves the pin enabled for it: both
keep working. The pins of `mask` not enabled yet are enabled, with no event
at registration. There is one watch per expander: a call replaces the
earlier one, and `None` removes it (its pins stay enabled). `reset()`,
`power_off()` and the soft reset remove it, as they disable every pin. A pin
is enabled only when the chip answers: on a chip missing or held in reset by
`power_off()`, the registration raises `OSError` and `watched()` leaves the
pin out. Register again after `power_on()`. A pin the watch enables again
also runs the handlers the program stored on it: `reset()` and `power_off()`
disable the pins but keep the program's handlers, so when `steami.Buttons`
sets its watch on the D-pad up again (at its next call after the reset), a
handler registered on a D-pad pin before the reset is called again.
`disable_interrupt()` clears the handlers of a pin.

Bus errors:

* A registration that hits a bus error raises `OSError` and leaves the pin
  disabled, even if it was enabled before: no callback of the pin runs, and
  `watched()` leaves it out. The other pins keep their state (a register
  that could not be read is never written), and their events read before
  the error are still delivered. Register again once the bus is back.
* The registration also delivers the pending events of the other pins, so
  an `OSError` it raises can come from a handler of another pin; the bus
  error is raised first when there are both. For a pin the watch follows,
  `watched()` tells whether it is enabled; for a pin of the program,
  registering again is harmless (no event at registration).
* `watch_changes()` tries every pin of `mask` even when one fails, as
  Arduino's `watchChanges()` does, then raises the first error: only the
  pins that failed are left out of `watched()`, and a new call enables
  them.
* `disable_interrupt()` tries the three registers it clears (GPINTEN,
  INTCON, DEFVAL) even when one fails, never writes one it could not read,
  clears the callbacks of the pin, then raises the first `OSError`. The pin
  gives no event either way.
* With an interrupt pin, a read that fails in the soft IRQ gives no event
  and raises nothing. The chip interrupt then stays set, so INT gives no
  new edge: a one-shot soft timer (`machine.Timer(-1)`) reads it again
  10 ms later, then twice as late after each failure, up to 1 s, with no
  limit on the number of tries, so the read works again once the bus is
  back. Any successful read (the soft IRQ, the timer, `interrupt_event()`
  or a registration) sets the delay back to 10 ms. There is one timer per
  expander, so failures close together never start a second chain of
  retries. `reset()`, `power_off()` and `disable_interrupt()` of the last
  enabled pin stop it.
* Past 8 queued reads, the read made once the queue is empty is retried
  the same way when it fails: it raises nothing, the next read (or the
  timer, with an interrupt pin) reads again.

Same semantics as arduino-steami-lib, except:

* Errors are raised: a registration, `disable_interrupt()`,
  `watch_changes()` and `interrupt_event()` raise `OSError` where Arduino's
  `interruptOnChange()`, `interruptOnFalling()`, `interruptOnRising()` and
  `interruptEvent()` return `false` (Arduino's `disableInterrupt()` and
  `watchChanges()` return nothing; `watched()` tells which pins the watch
  got).
* MicroPython has no `poll()`: the soft timer above reads the chip again,
  where Arduino keeps the interrupt flagged and reads again at the next
  `poll()` call of the sketch.
* A failed read after a queue overflow is read again (above); Arduino drops
  it, and the changes it missed come with the next interrupt.

## Examples

The library includes several practical examples:

| Example                | Description |
|-----------------------|------------|
| `buttons.py`          | Simple D-PAD button reading using polling (no interrupts) |
| `i2c_scan.py`         | Scan the internal and external I2C buses to detect connected devices |
| `reaction_timer.py`   | Reaction time game using D-PAD buttons and interrupts (best of 5 rounds) |
| `simon.py`            | Simon Says memory game using the D-PAD |
| `combination_lock.py` | Digital lock using a secret D-PAD sequence |
| `dpad_counter.py`     | Simple state machine: increment/decrement/reset/print using D-PAD |
| `morse_code.py`       | Morse code input using button press duration (dot/dash detection) |
| `binary_counter.py`   | 4-bit binary counter displayed on GPIO outputs (GPIO1–GPIO4 / pins 0–3) |  
| `dpad_piano.py`       | Play musical notes with the D-PAD and buzzer (multi-press = higher octave) |
| `music_player.py`     | Play an 8-bit melody on the buzzer for each D-PAD button (Tetris, Mario, Zelda, Pokemon) |
| `menu_navigation.py`  | Minimal centered UI for navigating a menu on the board screen (`steami.Screen`) |
| `sleep_on_button.py`  | Low-power example: wake the board from sleep using MCP23009E interrupts |

### How to run

```python
mpremote mount lib/mcp23009e run lib/mcp23009e/examples/buttons.py
```

## API

### MCP23009E Class

#### Constructor

```python
MCP23009E(i2c, address, reset_pin, interrupt_pin=None)
```

#### Main Methods

* `setup(gpx, direction, pullup, polarity)` - Configure a GPIO
* `set_level(gpx, level)` - Set output level
* `get_level(gpx)` - Read input level
* `interrupt_on_change(gpx, callback)` - Register change callback; `callback(level)` gets the level of the event (captured in INTCAP, or read in GPIO for a missed change). Raises `OSError` on a bus error, leaving the pin disabled, or when a handler of another pin raises it (see above)
* `interrupt_on_falling(gpx, callback)` - Register falling edge callback; raises `OSError` as `interrupt_on_change()`
* `interrupt_on_rising(gpx, callback)` - Register rising edge callback; raises `OSError` as `interrupt_on_change()`
* `interrupt_on_raising(gpx, callback)` - Deprecated alias of `interrupt_on_rising()`, kept for the whole 1.x series and removed in 2.0.0
* `disable_interrupt(gpx)` - Disable interrupts on a GPIO and clear its callbacks; a pin followed by `watch_changes()` stays enabled for it. Raises `OSError` on a bus error, once the three registers are tried
* `watch_changes(mask, callback)` - Follow the pins of `mask` with `callback(gpx, level)`, a callback the program does not replace (see above). Every pin of `mask` is tried, then the first `OSError` is raised; `watched()` leaves out only the pins that could not be enabled
* `watched()` - The pins the watch follows (one bit per pin); `0` without a watch

### MCP23009Pin Class

#### Constructor

```python
MCP23009Pin(mcp, pin_number, mode=-1, pull=-1, value=None)
```

#### Methods (machine.Pin compatible)

* `init(mode, pull, value)` - (Re)configure the pin
* `value(x=None)` - Get or set pin value
* `on()` - Set pin high
* `off()` - Set pin low
* `toggle()` - Toggle pin state
* `irq(handler, trigger)` - Configure interrupt; the handler receives the pin. Raises `OSError` as `interrupt_on_change()` (also for `MCP23009ActiveLowPin`)
* `irq_level()` - Level of the event being handled (0 or 1, `None` before the first one); read it in the handler
* `mode(mode=None)` - Get or set mode
* `pull(pull=None)` - Get or set pull configuration

#### Constants

* `MCP23009Pin.IN` / `MCP23009Pin.OUT` - Pin modes
* `MCP23009Pin.PULL_UP` - Pull-up configuration
* `MCP23009Pin.IRQ_FALLING` / `MCP23009Pin.IRQ_RISING` - Interrupt triggers

### MCP23009ActiveLowPin Class

Special pin class for **active-low configurations** (LEDs connected between VCC and GPIO).

The MCP23009E can sink more current (25mA) than it can source (~1mA). For LEDs and similar loads, use this configuration:

```
3.3V → [LED] → [Resistor 220-330Ω] → GPIO
```

With `MCP23009ActiveLowPin`, the logic is automatically inverted:

* `led.on()` → GPIO LOW → LED lights up
* `led.off()` → GPIO HIGH → LED turns off

#### Example

```python
from mcp23009e import MCP23009E, MCP23009ActiveLowPin

mcp = MCP23009E(bus, address=MCP23009_I2C_ADDR, reset_pin=reset)

# Create an active-low LED
led = MCP23009ActiveLowPin(mcp, 0)
led.on()   # LED lights up (GPIO goes LOW)
led.off()  # LED turns off (GPIO goes HIGH)
led.toggle()  # Toggle LED state
```

The API is identical to `MCP23009Pin` - just use `MCP23009ActiveLowPin` instead.

### Power Management

The driver provides simple hardware power management helpers through the reset pin:

#### Power off

```python
mcp.power_off()
```

Holds the reset pin low. The chip loses its configuration: register the
interrupt handlers again after `power_on()`. As `reset()`, it keeps the
handlers stored in the driver (see the watch above) and stops the retry
timer.

#### Power on

```python
mcp.power_on()
```

Releases the reset pin.

#### Reset

```python
mcp.reset()
```
Toggles the reset pin to perform a hardware reset. Interrupts are disabled
afterwards and the retry timer stops: register the handlers again. The
handlers stay stored in the driver, so a pin enabled again by the watch
(`steami.Buttons` sets it up again at its next call) calls them again;
`disable_interrupt()` clears them.
