"""Light the RGB LED of the board in red, green, blue, then in their mixes.

Works on every release (V1a, V1b and V1c). Each colour is on or off (no
brightness): two colours lit together mix (red and green give yellow), the
three give white. Press Ctrl-C to stop; the LED is turned off.
"""

from time import sleep_ms

from steami import Led

led = Led()

# One colour, then two, then the three.
STEPS = (
    ("red", (Led.RED,)),
    ("green", (Led.GREEN,)),
    ("blue", (Led.BLUE,)),
    ("yellow", (Led.RED, Led.GREEN)),
    ("cyan", (Led.GREEN, Led.BLUE)),
    ("magenta", (Led.RED, Led.BLUE)),
    ("white", (Led.RED, Led.GREEN, Led.BLUE)),
)

try:
    while True:
        for name, colors in STEPS:
            print(name)
            led.off()
            for color in colors:
                led.on(color)
            sleep_ms(500)
        # toggle() changes one colour: blink the blue one three times.
        led.off()
        for _ in range(6):
            led.toggle(Led.BLUE)
            sleep_ms(150)
except KeyboardInterrupt:
    pass
finally:
    led.off()
