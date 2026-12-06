"""Use the crocodile pads P24 and P28 with MCP23009Pin on the shared expander.

MCP23009Pin works like machine.Pin. Here it drives the pads of the board
through Steami.mcp23009e(), the MCP23009E expander shared with the rest of
the board. The pads are GPIO 0 to 3 of the expander: P28 is GP0, P24 is GP2.

The expander outputs are open-drain: they sink current to GND but cannot
source it, so the LED goes from 3V3 to the pad and lights when the pad is
driven to 0.

Wiring: an LED in series with a 220 ohm resistor between 3V3 (anode) and P28
(cathode), and a crocodile wire between P24 and a GND pad. The LED lights
while P24 is grounded.
"""

from time import sleep_ms

from mcp23009e.pin import MCP23009Pin
from steami import PAD_P24, PAD_P28, Steami

expander = Steami.mcp23009e()  # None if the expander does not answer

if expander is None:
    print("No MCP23009E expander")
else:
    contact = MCP23009Pin(expander, PAD_P24, MCP23009Pin.IN, MCP23009Pin.PULL_UP)
    led = MCP23009Pin(expander, PAD_P28, MCP23009Pin.OUT, value=1)
    try:
        while True:
            led.value(contact.value())  # P24 grounded: P28 at 0, LED on
            sleep_ms(20)
    finally:
        led.value(1)
